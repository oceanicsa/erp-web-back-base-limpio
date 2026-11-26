"""
Servicio para gestión de consecutivos de documentos.
Maneja la asignación, validación e incremento de consecutivos.
"""

import logging
from datetime import date
from typing import Optional

from django.contrib.auth import get_user_model
from django.db.utils import DatabaseError

from ewoa.core.tenant_transaction import atomic_tenant_from_context
from ewoa.inventory.constants.documento_constants import ClasesDocumentoConResolucion
from ewoa.inventory.errors.errores_consecutivo import (
    ConsecutivoCreateError,
    ConsecutivoFueraDeRangoError,
    ConsecutivoNoExisteError,
    ConsecutivoResolucionVencidaError,
)
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.resoluciones import Resolucion
from ewoa.inventory.models.tipo_documento import TipoDocumento, TipoDocumentoConsecutivo

User = get_user_model()

# Logger para el servicio de consecutivos
logger = logging.getLogger(__name__)


class ConsecutivoService:

    @staticmethod
    def _obtener_bodega_por_prefijo(prefijo: str) -> Optional[Bodega]:

        try:
            return Bodega.objects.only("id", "prefijo", "descripcion").get(
                prefijo=prefijo
            )
        except Bodega.DoesNotExist:
            return None

    @staticmethod
    @atomic_tenant_from_context
    def _obtener_consecutivo_objeto(
        tipo_documento: TipoDocumento, bodega: Bodega, crear_si_no_existe: bool = True
    ) -> TipoDocumentoConsecutivo:
        """
        Obtiene el objeto consecutivo para un tipo de documento y bodega.

        Args:
            tipo_documento: Tipo de documento
            bodega: Bodega
            crear_si_no_existe: Si True, crea el consecutivo si no existe. Si False, lanza error si no existe.

        Returns:
            TipoDocumentoConsecutivo: El objeto consecutivo

        Raises:
            ConsecutivoNoExisteError: Si crear_si_no_existe=False y el consecutivo no existe
        """
        if crear_si_no_existe:
            # Crear si no existe
            (
                consecutivo_obj,
                created,
            ) = TipoDocumentoConsecutivo.objects.select_for_update().get_or_create(
                tipo_documento=tipo_documento,
                bodega=bodega,
                defaults={"consecutivo": 0},
            )
            return consecutivo_obj
        else:
            # Solo obtener, no crear
            try:
                consecutivo_obj = (
                    TipoDocumentoConsecutivo.objects.select_for_update().get(
                        tipo_documento=tipo_documento, bodega=bodega
                    )
                )
                return consecutivo_obj
            except TipoDocumentoConsecutivo.DoesNotExist:
                raise ConsecutivoNoExisteError()

    @staticmethod
    def _obtener_siguiente_consecutivo(
        tipo_documento: TipoDocumento, bodega: Bodega, incrementar: bool = True
    ) -> int:

        try:
            consecutivo_obj = ConsecutivoService._obtener_consecutivo_objeto(
                tipo_documento, bodega, crear_si_no_existe=True
            )

            consecutivo = consecutivo_obj.consecutivo + 1

            if incrementar:
                consecutivo_obj.consecutivo = consecutivo
                consecutivo_obj.save(update_fields=["consecutivo"])

            return consecutivo

        except Exception as exc:
            raise ConsecutivoCreateError(
                mensaje=f"Error al obtener consecutivo: {str(exc)}",
                solucion="Verificar configuración de consecutivos.",
            ) from exc

    @staticmethod
    def _validar_resolucion_facturacion(
        tipo_documento: TipoDocumento,
        bodega: Bodega,
        consecutivo: int,
        fecha_documento: date,
    ) -> None:
        """Valida que exista una resolución válida para el consecutivo y fecha.

        Retorna sin error si la validación es exitosa.
        Lanza error específico si no hay resolución válida:
        - ConsecutivoNoExisteError: No hay resoluciones configuradas
        - ConsecutivoResolucionVencidaError: Resolución existe pero está vencida
        - ConsecutivoFueraDeRangoError: Consecutivo fuera del rango permitido
        """
        resoluciones = Resolucion.objects.filter(
            tipo_documento=tipo_documento,
            bodega=bodega,
        ).order_by("-fecha_expedicion")

        if not resoluciones.exists():
            # Crear un error más específico para cuando no hay resoluciones
            from ewoa.inventory.errors.errores_consecutivo import ConsecutivoCreateError

            raise ConsecutivoCreateError(
                mensaje=f"No existe resolución de facturación configurada para el tipo de documento '{tipo_documento.codigo}' y bodega '{bodega.descripcion}'",
                solucion="Configure una resolución de facturación en el módulo de resoluciones para este tipo de documento y bodega.",
            )

        # Procesar todas las resoluciones en un solo bucle para optimizar
        resolucion_en_rango_pero_no_vigente = False

        for resolucion in resoluciones:
            # Verificar si está en el rango usando el método del modelo
            en_rango = resolucion.es_rango_valido_para_numero(consecutivo)

            # Verificar vigencia usando el método del modelo
            vigente = resolucion.esta_vigente(fecha_documento)

            # Si cumple con rango Y vigencia, es válido
            if en_rango and vigente:
                return  # Validación exitosa, no lanza error

            # Si está en rango pero no vigente, recordarlo para error específico
            if en_rango and not vigente:
                resolucion_en_rango_pero_no_vigente = True

        # Si no encontró resolución válida, determinar el error específico
        if resolucion_en_rango_pero_no_vigente:
            # Existe resolución en rango pero no vigente
            raise ConsecutivoResolucionVencidaError()
        else:
            # No existe resolución con el rango correcto
            raise ConsecutivoFueraDeRangoError()

    @staticmethod
    @atomic_tenant_from_context
    def obtener_siguiente_consecutivo_documento(
        tipo_documento: TipoDocumento,
        prefijo: str,
        fecha_documento: date,
        incrementar: bool = True,
    ) -> int:

        bodega = ConsecutivoService._obtener_bodega_por_prefijo(prefijo)
        if not bodega:
            raise ConsecutivoCreateError(
                mensaje=f"No existe bodega con prefijo {prefijo}",
                solucion="Verificar prefijo del documento.",
            )

        consecutivo = ConsecutivoService._obtener_siguiente_consecutivo(
            tipo_documento, bodega, incrementar=incrementar
        )

        if ClasesDocumentoConResolucion.requiere_resolucion(tipo_documento):
            ConsecutivoService._validar_resolucion_facturacion(
                tipo_documento, bodega, consecutivo, fecha_documento
            )

        return consecutivo

    @staticmethod
    @atomic_tenant_from_context
    def decrementar_consecutivo_si_es_ultimo(
        tipo_documento: TipoDocumento, prefijo: str, numero_documento: int
    ) -> None:
        """
        Decrementar consecutivo si el número proporcionado es el último.
        Se usa cuando se elimina un documento.

        IMPORTANTE: Si falla, no lanza excepción (es operación secundaria).
        Pero sí loggea errores inesperados para debugging.
        """
        try:
            bodega = ConsecutivoService._obtener_bodega_por_prefijo(prefijo)
            if not bodega:
                logger.warning(
                    f"No se pudo decrementar consecutivo: bodega no encontrada para prefijo {prefijo}"
                )
                return

            consecutivo_obj = (
                TipoDocumentoConsecutivo.objects.select_for_update()
                .filter(tipo_documento=tipo_documento, bodega=bodega)
                .first()
            )

            if consecutivo_obj and consecutivo_obj.consecutivo == numero_documento:
                consecutivo_obj.consecutivo = numero_documento - 1
                consecutivo_obj.save(update_fields=["consecutivo"])
                logger.info(
                    f"Consecutivo decrementado: {tipo_documento.codigo} - {prefijo} -> {numero_documento - 1}"
                )

        except DatabaseError as exc:
            # Errores de BD esperados/transitorios (conexión, bloqueos, etc.)
            # Registrado como WARNING porque es una operación secundaria y no crítica
            logger.warning(
                f"Error de BD al decrementar consecutivo para {tipo_documento.codigo} - {prefijo}: {exc}",
                exc_info=True,
            )
        except Exception as exc:
            # Cualquier otro error inesperado (bugs, errores de lógica, etc.)
            logger.exception(
                f"Error inesperado al decrementar consecutivo para {tipo_documento.codigo} - {prefijo}: {exc}"
            )

    @staticmethod
    @atomic_tenant_from_context
    def actualizar_consecutivo_si_menor(
        tipo_documento: TipoDocumento, prefijo: str, valor_minimo: int
    ) -> None:
        """
        Actualiza el consecutivo a valor_minimo si el actual es menor.
        Se usa cuando ya existen documentos con números mayores al de la tabla
        (ej. importación o creación manual) para evitar "ya existe" al crear sin número.
        """
        bodega = ConsecutivoService._obtener_bodega_por_prefijo(prefijo)
        if not bodega:
            return
        try:
            consecutivo_obj = ConsecutivoService._obtener_consecutivo_objeto(
                tipo_documento, bodega, crear_si_no_existe=True
            )
            if consecutivo_obj.consecutivo < valor_minimo:
                consecutivo_obj.consecutivo = valor_minimo
                consecutivo_obj.save(update_fields=["consecutivo"])
                logger.info(
                    "Consecutivo sincronizado: %s - %s -> %s",
                    tipo_documento.codigo,
                    prefijo,
                    valor_minimo,
                )
        except Exception as exc:
            logger.warning(
                "No se pudo sincronizar consecutivo para %s - %s: %s",
                tipo_documento.codigo,
                prefijo,
                exc,
            )

    @staticmethod
    def obtener_consecutivo_actual(tipo_documento: TipoDocumento, prefijo: str) -> int:
        """
        Obtener el consecutivo actual sin incrementarlo.

        Returns:
            int: Número del consecutivo actual (0 si no existe o hay error)
        """
        try:
            bodega = ConsecutivoService._obtener_bodega_por_prefijo(prefijo)
            if not bodega:
                logger.warning(
                    f"Bodega no encontrada para prefijo {prefijo} al obtener consecutivo actual"
                )
                return 0

            consecutivo_obj = TipoDocumentoConsecutivo.objects.filter(
                tipo_documento=tipo_documento, bodega=bodega
            ).first()

            return consecutivo_obj.consecutivo if consecutivo_obj else 0

        except DatabaseError as exc:
            logger.error(
                f"Error de BD al obtener consecutivo actual para {tipo_documento.codigo} - {prefijo}: {exc}",
                exc_info=True,
            )
            return 0
        except Exception as exc:
            logger.exception(
                f"Error inesperado al obtener consecutivo actual para {tipo_documento.codigo} - {prefijo}: {exc}"
            )
            return 0
