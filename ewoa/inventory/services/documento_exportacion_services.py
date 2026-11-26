"""
Servicios para el manejo de información de exportación en documentos de inventario
"""

from typing import TYPE_CHECKING, Any, Dict

from django.contrib.auth import get_user_model
from django.db import transaction

from ewoa.inventory.errors.errores_documento import (
    DocumentoInvalidDataError,
    DocumentoNotFoundError,
    DocumentoPermissionError,
    DocumentoRequiredFieldError,
)
from ewoa.inventory.models.documentos import Documento, DocumentoExportacion
from ewoa.inventory.serializers.documentos import DocumentoExportacionSerializer

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()


class DocumentoExportacionService:
    """Servicio para manejar la lógica de negocio de información de exportación"""

    # Campos requeridos (todos excepto observaciones)
    CAMPOS_REQUERIDOS = [
        "responsable_encargado",
        "lugar_de_salida",
        "medio_de_transporte",
        "tipo_documento_transporte",
        "numero_documento_transporte",
        "transportadora_tramitadora",
        "pais_origen_mercancia",
        "destino",
        "medio_de_pago",
        "compania_de_seguro",
        "nombre_moneda",
        "terminos_entrega",
        "riesgo_perdida",
        "codigo_responsabilidad",
    ]

    # Valor por defecto para observaciones
    OBSERVACIONES_DEFAULT = "NINGUNA"

    # Longitud mínima para nombre_moneda
    LONGITUD_MINIMA_MONEDA = 3

    # Valores válidos para codigo_responsabilidad
    CODIGOS_RESPONSABILIDAD_VALIDOS = [
        "CFR",  # Costo y flete
        "CIF",  # Costo, flete y seguro
        "CIP",  # Transporte y Seguro Pagados hasta
        "CPT",  # Transporte Pagado Hasta
        "DAP",  # Entregado en un Lugar
        "DDP",  # Entregado con Pago de Derechos
        "DPU",  # Entregada en Lugar Descargada
        "EXW",  # En Fábrica
        "FAS",  # Franco al costado del buque
        "FCA",  # Franco transportista
        "FOB",  # Franco a bordo
    ]

    @staticmethod
    def validate_permissions(user: "AbstractUser") -> None:
        """Validar permisos del usuario para modificar documentos"""
        if not user.is_authenticated:
            raise DocumentoPermissionError()

        if not user.has_perm("inventory.change_documento"):
            raise DocumentoPermissionError(action="update")

    @staticmethod
    def _validar_documento(documento_id: int) -> Documento:
        """Validar que el documento existe"""
        try:
            documento = Documento.objects.select_related("tipo_de_documento").get(
                id=documento_id
            )
        except Documento.DoesNotExist as exc:
            raise DocumentoNotFoundError() from exc

        return documento

    @staticmethod
    def _validar_campos_requeridos(data: Dict[str, Any]) -> None:
        """Validar que todos los campos requeridos estén presentes"""
        campos_faltantes = []

        for campo in DocumentoExportacionService.CAMPOS_REQUERIDOS:
            valor = data.get(campo)
            if valor is None or (isinstance(valor, str) and valor.strip() == ""):
                campos_faltantes.append(campo)

        if campos_faltantes:
            # Si hay múltiples campos faltantes, usar el primero para el mensaje
            campo = campos_faltantes[0]
            raise DocumentoRequiredFieldError(
                campo=campo,
                detail={
                    "message": "Falta(n) dato(s) requerido(s)",
                    "errors": [
                        {
                            "code": "DOCINV_004",
                            "message": "Todos los datos de exportación son requeridos.",
                            "solution": f"Proporcione un valor válido para el campo {campo}.",
                            "field": campo,
                        }
                    ],
                },
            )

    @staticmethod
    def _validar_nombre_moneda(nombre_moneda: str) -> None:
        """Validar que nombre_moneda tenga longitud mínima de 3"""
        if (
            len(nombre_moneda.strip())
            < DocumentoExportacionService.LONGITUD_MINIMA_MONEDA
        ):
            raise DocumentoInvalidDataError(
                mensaje="El valor para moneda debe ser de longitud mínima 3",
                solucion=f"Proporcione un valor para nombre_moneda con al menos {DocumentoExportacionService.LONGITUD_MINIMA_MONEDA} caracteres",
                error_code="DOCINV_006",
            )

    @staticmethod
    def _validar_codigo_responsabilidad(codigo_responsabilidad: str) -> None:
        """Validar que codigo_responsabilidad sea uno de los valores permitidos"""
        codigo_upper = codigo_responsabilidad.strip().upper()
        if (
            codigo_upper
            not in DocumentoExportacionService.CODIGOS_RESPONSABILIDAD_VALIDOS
        ):
            valores_validos = ", ".join(
                DocumentoExportacionService.CODIGOS_RESPONSABILIDAD_VALIDOS
            )
            raise DocumentoInvalidDataError(
                mensaje=f"El código de responsabilidad '{codigo_responsabilidad}' no es válido",
                solucion=f"Proporcione uno de los siguientes valores: {valores_validos}",
                error_code="DOCINV_006",
            )

    @staticmethod
    def _preparar_datos(data: Dict[str, Any]) -> Dict[str, Any]:
        """Preparar datos para guardar, aplicando valores por defecto"""
        datos_preparados = data.copy()

        # Si observaciones no se proporciona o está vacío, usar valor por defecto
        if not datos_preparados.get("observaciones") or (
            isinstance(datos_preparados.get("observaciones"), str)
            and datos_preparados.get("observaciones").strip() == ""
        ):
            datos_preparados["observaciones"] = (
                DocumentoExportacionService.OBSERVACIONES_DEFAULT
            )

        return datos_preparados

    @staticmethod
    @transaction.atomic
    def registrar_exportacion(
        user: "AbstractUser", documento_id: int, data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Registrar o actualizar información de exportación de un documento.

        Args:
            user: Usuario que realiza la operación
            documento_id: ID del documento
            data: Datos de exportación

        Returns:
            Dict con el mensaje y los datos registrados

        Raises:
            DocumentoPermissionError: Si el usuario no tiene permisos
            DocumentoNotFoundError: Si el documento no existe
            DocumentoRequiredFieldError: Si faltan campos requeridos
            DocumentoInvalidDataError: Si nombre_moneda no cumple longitud mínima
        """
        # Validar permisos
        DocumentoExportacionService.validate_permissions(user)

        # Validar que el documento existe
        documento = DocumentoExportacionService._validar_documento(documento_id)

        # Validar campos requeridos
        DocumentoExportacionService._validar_campos_requeridos(data)

        # Validar nombre_moneda
        nombre_moneda = data.get("nombre_moneda", "").strip()
        DocumentoExportacionService._validar_nombre_moneda(nombre_moneda)

        # Validar codigo_responsabilidad
        codigo_responsabilidad = data.get("codigo_responsabilidad", "").strip()
        DocumentoExportacionService._validar_codigo_responsabilidad(
            codigo_responsabilidad
        )

        # Preparar datos (aplicar valores por defecto)
        datos_preparados = DocumentoExportacionService._preparar_datos(data)

        # Crear o actualizar información de exportación
        documento_exportacion, _ = DocumentoExportacion.objects.update_or_create(
            documento=documento,
            defaults=datos_preparados,
        )

        # Serializar respuesta
        serializer = DocumentoExportacionSerializer(documento_exportacion)

        return {
            "message": "Información Exportación Registrada",
            "data": serializer.data,
        }

    @staticmethod
    def consultar_informacion_exportacion(
        user: "AbstractUser", documento_id: Documento
    ) -> Dict[str, Any]:
        """Consultar información de exportación de un documento"""
        # Validar permisos
        try:
            DocumentoExportacionService.validate_permissions(user)

            # Validar que el documento existe
            documento = DocumentoExportacionService._validar_documento(documento_id)

            # Consultar información de exportación
            documento_exportacion = DocumentoExportacion.objects.get(
                documento=documento
            )

            # Serializar respuesta
            serializer = DocumentoExportacionSerializer(documento_exportacion)
            return {
                "message": "Información Exportación Consultada",
                "data": serializer.data,
            }
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoInvalidDataError,
        ) as e:
            raise
        except Exception:
            raise DocumentoNotFoundError()
