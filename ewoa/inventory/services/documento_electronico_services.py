"""
Servicio para manejo de documentos electrónicos.
"""

# pylint: disable=wrong-import-position,unused-import,fixme,superfluous-parens
# pylint: disable=no-else-return,raise-missing-from,protected-access
# pylint: disable=broad-exception-caught,unnecessary-pass,too-many-arguments
# pylint: disable=no-self-argument,redefined-outer-name,reimported

import base64
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from decimal import Decimal
from io import BytesIO
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

from django.utils.translation import gettext as _


def convertir_decimal_a_serializable(obj: Any) -> Any:
    """Convierte recursivamente todos los objetos Decimal a float para serialización
    JSON.

    Args:
        obj: Objeto a convertir (puede ser dict, list, Decimal, u otro tipo)

    Returns:
        Objeto con todos los Decimal convertidos a float
    """
    if isinstance(obj, Decimal):
        return float(obj)
    elif isinstance(obj, dict):
        return {
            key: convertir_decimal_a_serializable(value) for key, value in obj.items()
        }
    elif isinstance(obj, list):
        return [convertir_decimal_a_serializable(item) for item in obj]
    elif isinstance(obj, tuple):
        return tuple(convertir_decimal_a_serializable(item) for item in obj)
    else:
        return obj


from django.contrib.auth import get_user_model
from django.db import connections

User = get_user_model()

if TYPE_CHECKING:
    from ewoa.inventory.models.documentos import DocumentoItem

from ewoa.common.models.pais import Pais
from ewoa.common.models.tercero import (
    DianResponsabilidad,
    DianTipoDeImpuesto,
    Tercero,
    TerceroEmail,
    TerceroResponsabilidadDian,
    TerceroTelefono,
    TerceroTipoDeImpuestoDian,
)
from ewoa.core.models.unidad_medida import UnidadDeMedida
from ewoa.inventory.constants.documento_electronico_constants import (
    DocumentoInfo,
    RutasRespuestaDian,
    TipoRespuestaDianChoices,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento import (
    DocumentoNotFoundError,
    DocumentoPermissionError,
)
from ewoa.inventory.errors.errores_documento_electronico import (
    DocumentoElectronicoAnuladoError,
    DocumentoElectronicoClaseNoSoportadaError,
    DocumentoElectronicoEstadoInvalidoError,
    DocumentoElectronicoFacturaOrigenAnuladaError,
    DocumentoElectronicoFacturaOrigenNoEnviadaError,
    DocumentoElectronicoFacturaOrigenNoExisteError,
    DocumentoElectronicoNoElectronicoError,
    DocumentoElectronicoNoExisteError,
    DocumentoElectronicoNoPagadoError,
    DocumentoElectronicoResolucionNoEncontradaError,
    DocumentoElectronicoSinItemsError,
)
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoElectronico,
    DocumentoExportacion,
    DocumentoItem,
    DocumentoPago,
    EstadoEnvioChoices,
    EstadoPagoChoices,
)
from ewoa.inventory.models.forma_pago import FormaDePago, ValoresMetodoDePagoDian
from ewoa.inventory.models.productos import ProductoPrecio
from ewoa.inventory.models.resoluciones import Resolucion
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.utils.faclatam_prefijos import (
    prefijo_faclatam_nota_credito_desde_facturacion,
    prefijo_faclatam_nota_debito_desde_facturacion,
)
from ewoa.inventory.utils.nit_dv import CODIGOS_DIAN_CON_DV, calcular_dv_nit


class DocumentoElectronicoService:
    """
    Servicio para operaciones con documentos electrónicos.
    """

    # Diccionario que mapea códigos de regla a sus handlers específicos
    # Se inicializa con handlers por defecto
    _handlers_por_regla: Dict[str, callable] = {}
    _handlers_inicializados: bool = False

    @staticmethod
    def _inicializar_handlers_por_defecto() -> None:
        """
        Inicializa los handlers por defecto para reglas específicas.
        """
        if DocumentoElectronicoService._handlers_inicializados:
            return

        # Registrar handler para regla 90 (fecha/hora recibido DIAN)
        DocumentoElectronicoService.registrar_handler_regla(
            "90", DocumentoElectronicoService._procesar_regla_90
        )

        DocumentoElectronicoService._handlers_inicializados = True

    _ESTADOS_ENVIO_REENVIO = (
        EstadoEnvioChoices.SIN_ENVIAR,
        EstadoEnvioChoices.ENVIANDO,
        EstadoEnvioChoices.ERROR,
    )
    _FORMATOS_FECHA_DIAN = (
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%S.%f%z",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M:%S.%f",
        "%Y-%m-%d %H:%M:%S",
    )

    @staticmethod
    def _documento_tiene_detalle_para_envio(documento_obj, items_qs) -> bool:
        from ewoa.inventory.services.documento_electronico_gasto_lineas import (
            documento_tiene_detalle_para_envio,
        )

        return documento_tiene_detalle_para_envio(documento_obj, items_qs)

    @staticmethod
    def _validar_condiciones_basicas_envio(documento_obj, items_qs) -> None:
        if not documento_obj.es_documento_electronico():
            raise DocumentoElectronicoNoElectronicoError()

        if documento_obj.esta_anulado():
            raise DocumentoElectronicoAnuladoError()

        if (
            documento_obj.forma_pago_requiere_pago_multiple()
            and not documento_obj.es_pagado()
        ):
            raise DocumentoElectronicoNoPagadoError()

        if not DocumentoElectronicoService._documento_tiene_detalle_para_envio(
            documento_obj, items_qs
        ):
            raise DocumentoElectronicoSinItemsError()

    @staticmethod
    def _validar_estado_para_envio(documento_electronico) -> None:
        if not documento_electronico:
            raise DocumentoElectronicoNoExisteError()

        if (
            documento_electronico.estado_envio
            not in DocumentoElectronicoService._ESTADOS_ENVIO_REENVIO
        ):
            raise DocumentoElectronicoEstadoInvalidoError(
                estado_actual=documento_electronico.estado_envio
            )

    @staticmethod
    def _nota_exige_factura_origen(documento_obj, documento_electronico) -> bool:
        clase = documento_obj.tipo_de_documento.clase_documento
        es_nota = clase in (
            TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
        )
        sin_referencia = (
            documento_electronico.nota_credito_sin_doc_referenciado
            or documento_electronico.nota_debito_sin_doc_referenciado
        )
        return es_nota and not sin_referencia

    @staticmethod
    def _validar_factura_origen_enviada(documento_obj, using_db=None) -> None:
        if not documento_obj.factura_origen:
            raise DocumentoElectronicoFacturaOrigenNoExisteError()

        factura_origen = documento_obj.factura_origen
        if factura_origen.esta_anulado():
            raise DocumentoElectronicoFacturaOrigenAnuladaError()

        qs = DocumentoElectronico.objects
        if using_db:
            qs = qs.using(using_db)
        factura_electronica = qs.filter(documento=factura_origen).first()
        if not factura_electronica:
            raise DocumentoElectronicoFacturaOrigenNoEnviadaError(estado_actual=None)
        if factura_electronica.estado_envio != EstadoEnvioChoices.ENVIADO:
            raise DocumentoElectronicoFacturaOrigenNoEnviadaError(
                estado_actual=factura_electronica.estado_envio
            )

    @staticmethod
    def _validar_y_resolver_documento_electronico_para_envio(
        documento_obj: Documento,
        items_qs,
        *,
        using_db: str | None = None,
    ) -> DocumentoElectronico:
        DocumentoElectronicoService._validar_condiciones_basicas_envio(
            documento_obj, items_qs
        )
        de_qs = DocumentoElectronico.objects
        if using_db:
            de_qs = de_qs.using(using_db).select_related("tipo_de_operacion_dian")
        documento_electronico = de_qs.filter(documento=documento_obj).first()
        DocumentoElectronicoService._validar_estado_para_envio(documento_electronico)
        if DocumentoElectronicoService._nota_exige_factura_origen(
            documento_obj, documento_electronico
        ):
            if using_db:
                DocumentoElectronicoService._validar_factura_origen_enviada(
                    documento_obj, using_db=using_db
                )
            else:
                DocumentoElectronicoService._validar_factura_origen_enviada(
                    documento_obj
                )
        return documento_electronico

    @staticmethod
    def validar_documento_para_envio(
        user: Any, documento_id: int
    ) -> Tuple[Documento, DocumentoElectronico]:
        """Valida que un documento pueda ser enviado para facturación electrónica.

        Args:
            user: Usuario que realiza la operación
            documento_id: ID del documento a validar

        Returns:
            Tupla con (documento, documento_electronico) si todas las validaciones pasan

        Raises:
            DocumentoPermissionError: Si el usuario no tiene permisos
            DocumentoNotFoundError: Si el documento no existe
            DocumentoElectronicoNoElectronicoError: Si el documento no es electrónico
            DocumentoElectronicoAnuladoError: Si el documento está anulado
            DocumentoElectronicoNoPagadoError: Si requiere pago múltiple y no está pagado
            DocumentoElectronicoSinItemsError: Si el documento no tiene items
            DocumentoElectronicoNoExisteError: Si no existe registro de DocumentoElectronico
            DocumentoElectronicoEstadoInvalidoError: Si el estado no es válido para envío
            DocumentoElectronicoFacturaOrigenNoExisteError: Si NC/ND no tiene factura origen
            DocumentoElectronicoFacturaOrigenAnuladaError: Si la factura origen está anulada
            DocumentoElectronicoFacturaOrigenNoEnviadaError: Si la factura origen no está enviada
        """
        # Obtener el documento (valida permisos)
        DocumentoService.get_documento_by_id(user, documento_id)
        try:
            documento_obj = Documento.objects.select_related(
                "tipo_de_documento", "factura_origen"
            ).get(id=documento_id)
        except Documento.DoesNotExist:
            raise DocumentoNotFoundError()

        documento_electronico = DocumentoElectronicoService._validar_y_resolver_documento_electronico_para_envio(
            documento_obj, documento_obj.documentos_items
        )

        return documento_obj, documento_electronico

    @staticmethod
    def validar_documento_para_envio_sin_permisos(
        documento_id: int, using_db: str = "default"
    ) -> Tuple[Documento, DocumentoElectronico]:
        """Valida que un documento pueda ser enviado para facturación electrónica, sin
        validar permisos de usuario. Para uso en tareas programadas o comandos.

        Args:
            documento_id: ID del documento a validar
            using_db: Alias de la base de datos donde están documento y documento_electronico

        Returns:
            Tupla con (documento, documento_electronico) si todas las validaciones pasan

        Raises:
            DocumentoNotFoundError: Si el documento no existe
            DocumentoElectronicoNoElectronicoError: Si el documento no es electrónico
            DocumentoElectronicoAnuladoError: Si el documento está anulado
            DocumentoElectronicoNoPagadoError: Si requiere pago múltiple y no está pagado
            DocumentoElectronicoSinItemsError: Si el documento no tiene items
            DocumentoElectronicoNoExisteError: Si no existe registro de DocumentoElectronico
            DocumentoElectronicoEstadoInvalidoError: Si el estado no es válido para envío
            DocumentoElectronicoFacturaOrigenNoExisteError: Si NC/ND no tiene factura origen
            DocumentoElectronicoFacturaOrigenAnuladaError: Si la factura origen está anulada
            DocumentoElectronicoFacturaOrigenNoEnviadaError: Si la factura origen no está enviada
        """
        try:
            documento_obj = (
                Documento.objects.using(using_db)
                .select_related(
                    "tipo_de_documento",
                    "factura_origen",
                    "tercero",
                    "tercero__tipo_identificacion",
                    "tercero__ciudad",
                    "tercero__ciudad__region",
                    "tercero__ciudad__region__pais",
                    "forma_de_pago",
                    "forma_de_pago__medio_pago_dian",
                )
                .get(id=documento_id)
            )
        except Documento.DoesNotExist:
            raise DocumentoNotFoundError()

        documento_electronico = DocumentoElectronicoService._validar_y_resolver_documento_electronico_para_envio(
            documento_obj,
            documento_obj.documentos_items.using(using_db),
            using_db=using_db,
        )

        return documento_obj, documento_electronico

    def __init__(
        self, documento: Documento, documento_electronico: DocumentoElectronico
    ):
        """Inicializa el servicio con un documento y su registro electrónico.

        Args:
            documento: Instancia del documento
            documento_electronico: Instancia del documento electrónico
        """
        self.documento = documento
        self.documento_electronico = documento_electronico
        self.datos: Dict[str, Any] = {}

    def _get_db(self) -> str:
        """Alias de BD del documento para consultas multi-BD (p.

        ej. reenvío por empresa).
        """
        return getattr(self.documento._state, "db", None) or "default"

    def _get_clase_documento_db(self) -> int:
        """Obtiene la clase de documento consultando explícitamente la BD del tenant.

        Nota: Evitamos acceder a `self.documento.tipo_de_documento.clase_documento`
        porque el acceso por FK puede terminar en otra conexión (router/default)
        y romper el flujo dejando `resolution_number`/`prefix` en `None`.
        """
        db = self._get_db()
        tipo_de_documento_id = getattr(self.documento, "tipo_de_documento_id", None)
        if not tipo_de_documento_id:
            # Fallback: si ya viene precargado, al menos usamos lo que ya esté en memoria.
            tipo_doc = getattr(self.documento, "tipo_de_documento", None)
            if tipo_doc is not None:
                return tipo_doc.clase_documento
            raise ValueError(_("Documento sin tipo_de_documento_id"))

        from ewoa.inventory.models.tipo_documento import TipoDocumento

        clase_doc = (
            TipoDocumento.objects.using(db)
            .filter(id=tipo_de_documento_id)
            .values_list("clase_documento", flat=True)
            .first()
        )
        if clase_doc is None:
            raise ValueError(
                f"No se encontró TipoDocumento id={tipo_de_documento_id} en {db}"
            )
        return int(clase_doc)

    def _get_tipo_operacion_dian_faclatam_id_db(self) -> Optional[int]:
        """Obtiene faclatam_id de DianTiposOperaciones consultando explícitamente la BD
        del tenant.

        Evita acceder a `self.documento_electronico.tipo_de_operacion_dian` (FK) porque el ORM
        puede disparar una consulta en otra conexión (router/default) y romper el payload.
        """
        db = self._get_db()
        tipo_operacion_dian_id = getattr(
            self.documento_electronico, "tipo_de_operacion_dian_id", None
        )
        if not tipo_operacion_dian_id:
            return None

        from ewoa.inventory.models.tasa_impuestos import DianTiposOperaciones

        faclatam_id = (
            DianTiposOperaciones.objects.using(db)
            .filter(id=tipo_operacion_dian_id)
            .values_list("faclatam_id", flat=True)
            .first()
        )
        return int(faclatam_id) if faclatam_id is not None else None

    def _get_documentos_items_queryset(self):
        """
        Queryset de items del documento con relaciones precargadas (multi-BD).
        """
        return (
            DocumentoItem.objects.using(self._get_db())
            .filter(documento=self.documento)
            .select_related(
                "producto",
                "producto__unidad_medida",
                "producto__unidad_medida__dian_unidad",
            )
            .prefetch_related("producto__producto_precio")
        )

    def _items_para_facturacion_electronica(self) -> list:
        from ewoa.inventory.services.documento_electronico_gasto_lineas import (
            items_para_facturacion_electronica,
        )

        return items_para_facturacion_electronica(self)

    def cargar_datos_para_envio(self) -> Dict[str, Any]:
        """Carga los datos del documento según su clase para envío electrónico.

        Despacha al método de carga correspondiente según
        documento.tipo_de_documento.clase_documento:
        - 1 (Factura Venta): _cargar_datos_factura_venta_nacional
        - 2 (NC Factura Venta) o 3 (ND Factura Venta): _cargar_datos_documento_notadc

        Returns:
            Dict con los datos listos para enviar a Faclatam.

        Raises:
            DocumentoElectronicoClaseNoSoportadaError: Si la clase no es 1, 2 o 3.
        """
        clase_documento = self._get_clase_documento_db()
        if clase_documento == TipoDocumentoConstants.CLASE_FACTURA_VENTA:

            return self._cargar_datos_factura_venta_nacional()
        if clase_documento in (
            TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
        ):

            return self._cargar_datos_documento_notadc()
        raise DocumentoElectronicoClaseNoSoportadaError(clase_documento=clase_documento)

    def _cargar_datos_factura_venta_nacional(self) -> Dict[str, Any]:
        """
        Carga y estructura todos los datos necesarios para enviar un documento electrónico a Faclatam.

        Este método es el punto central que orquesta la carga de todos los datos del documento,
        incluyendo información básica, cliente, pagos, totales, líneas de detalle e impuestos.

        Estructura del proceso:
        1. Datos básicos del documento (número, tipo, fecha, hora, resolución)
        2. Configuración de envío (email)
        3. Datos del cliente/vendedor
        4. Forma de pago
        5. Totales legales monetarios
        6. Líneas de detalle (items)
        7. Impuestos totales

        Returns:
            Dict con todos los datos estructurados y listos para serialización JSON

        Raises:
            DocumentoElectronicoFacturaOrigenNoExisteError: Si falta la factura origen.

        ========================================================================
        FUNCIONALIDADES PENDIENTES DE IMPLEMENTAR
        ========================================================================

        1. SECTOR SALUD
           - Campo requerido: DocumentoElectronico.es_sector_salud o campo relacionado
           - Impacto: No se reportan campos de salud cuando aplica

        2. DOCUMENTO EQUIVALENTE POS
           - Método: _cargar_datos_doc_equivalente_pos() (existe pero está vacío)
           - Impacto: No se reporta información de documentos equivalentes POS

        3. ORDEN DE COMPRA
           - Campo requerido: Verificar si Documento.orden_de_compra existe
           - Método: _cargar_info_orden_de_compra() (existe pero retorna placeholder)
           - Impacto: No se reporta referencia a orden de compra

        4. CARGOS Y DESCUENTOS DE CABECERA
           - Método: _cargar_cargos_descuentos() (existe pero retorna lista vacía)
           - Impacto: Por ahora se envía colección vacía (según especificación)

        5. RETENCIONES (with_holding_tax_total)
           - Impacto: Se envía lista vacía (pendiente de implementar lógica de retenciones)

        6. DETALLES TRIBUTARIOS DEL CLIENTE
           - Campo requerido: Tercero.detalles_tributarios (no existe)
           - Impacto: customer["tax_id"] = None

        7. REGISTRO MERCANTIL
           - Campo requerido: Tercero.registro_mercantil (no existe)
           - Impacto: Se usa valor hardcodeado "0000000-00"

        8. ZONA POSTAL
           - Campo requerido: Ciudad.zona_postal (no existe)
           - Impacto: No se reporta postal_zone_code para documentos de soporte

        9. LÓGICA DE NO RESIDENTE
           - Campos requeridos:
             * Documento.tipo_procedencia (no existe)
             * TerceroDatos.NO_RESIDENTE (constante no definida)
             * Ciudad.desc_departamento o Region.desc_departamento (no existe)
           - Impacto: No se maneja correctamente clientes no residentes

        10. AJUSTE DE VALORES DE IMPUESTOS EN ITEMS
            - Método: _ajustar_valor_impuesto_item() (existe pero está vacío)
            - Impacto: No se realizan ajustes de impuestos si son necesarios

        11. PRODUCTO GRATIS
            - Campo requerido: DocumentoItem.es_producto_gratis (verificar si existe)
            - Impacto: No se marca correctamente productos gratis

        12. CARGOS TOTALES
            - Campo requerido: Verificar si Documento tiene campo de cargos
            - Método: _cargar_cargos_total() (retorna 0)
            - Impacto: charge_total_amount siempre es 0

        13. BOLSAS EN ITEMS
            - Lógica comentada en _cargar_impuestos_items()
            - Nota: Las bolsas se manejan a nivel de documento, no de item
            - Impacto: No se reportan bolsas en los impuestos de items (se manejan en totales)
        """
        # ========================================================================
        # 1. DATOS BÁSICOS DEL DOCUMENTO
        # ========================================================================

        # Número del documento (sin prefijo)
        # Fuente: Documento.numero_documento
        self.datos["number"] = self.documento.numero_documento

        # Tipo de documento según Faclatam
        # Mapea la clase de documento interna a los IDs de Faclatam:
        # - Factura Venta (1) -> 1 (normal) o 2 (exportación)
        # - NC Factura Venta (2) -> 4
        # - ND Factura Venta (3) -> 5
        # - Doc. Soporte (7) -> 11
        # - Nota Ajuste Doc. Soporte (8) -> 13
        self.datos["type_document_id"] = self._obtener_type_document_id()

        # Tipo de operación DIAN
        # Fuente: DocumentoElectronico.tipo_de_operacion_dian.faclatam_id
        self.datos["type_operation"] = self._get_tipo_operacion_dian_faclatam_id_db()

        # Fecha del documento (formato YYYY-MM-DD)
        # Fuente: Documento.fecha
        self.datos["date"] = self.documento.fecha.strftime("%Y-%m-%d")

        # Hora de creación del documento (formato HH:MM:SS)
        # Fuente: Documento.created_at
        self.datos["time"] = self.documento.created_at.strftime("%H:%M:%S")

        # ========================================================================
        # 2. RESOLUCIÓN DE FACTURACIÓN
        # ========================================================================
        # Busca la resolución asociada al documento por:
        # 1. DocumentoResoluciones (si ya está asignada)
        # 2. Búsqueda dinámica por tipo_documento, bodega (prefijo) y rango de numeración
        # Este método solo debe ejecutarse para Factura Venta.
        # Si por alguna razón se invoca con una clase distinta, es mejor fallar
        # que enviar datos incompletos (`resolution_number` y `prefix` en None).
        resolucion = self._obtener_resolucion()
        if not resolucion:
            raise DocumentoElectronicoResolucionNoEncontradaError()
        # Número de resolución
        # Fuente: Resolucion.numero_resolucion
        self.datos["resolution_number"] = (
            resolucion.numero_resolucion if resolucion else None
        )
        # Prefijo de facturación
        # Fuente: Resolucion.prefijo_facturacion
        self.datos["prefix"] = resolucion.prefijo_facturacion if resolucion else None

        # ========================================================================
        # 3. CONFIGURACIÓN DE ENVÍO POR EMAIL
        # ========================================================================
        # Verifica si el tercero tiene algún correo con envío de facturación electrónica habilitado
        # Busca en TerceroEmail donde envio_factura_electronica = True
        self.datos["sendmail"] = False
        if self.documento.tercero:
            tiene_email_facturacion = (
                TerceroEmail.objects.using(self._get_db())
                .filter(tercero=self.documento.tercero, envio_factura_electronica=True)
                .exists()
            )
            self.datos["sendmail"] = tiene_email_facturacion

        # ========================================================================
        # 4. SECTOR SALUD (PENDIENTE DE IMPLEMENTAR)
        # ========================================================================
        # TODO: Pendiente por definir
        # - Campo requerido: DocumentoElectronico.es_sector_salud o campo relacionado
        # - Cuando se implemente, descomentar y completar:
        # if self.documento_electronico.es_sector_salud:
        #     self.datos["health_fields"] = self._cargar_datos_sector_salud()

        # ========================================================================
        # 5. DATOS DEL CLIENTE O VENDEDOR
        # ========================================================================
        # Para documentos de soporte se usa "seller" (vendedor)
        # Para documentos normales se usa "customer" (cliente)
        # Ambos usan el mismo método _cargar_datos_cliente() que extrae datos del Tercero
        if self._es_documento_soporte():
            self.datos["seller"] = self._cargar_datos_cliente()
        else:
            self.datos["customer"] = self._cargar_datos_cliente()

        # ========================================================================
        # 6. FORMA DE PAGO
        # ========================================================================
        # Carga las formas de pago del documento:
        # - Valida que esté pagado si es pago múltiple
        # - Valida método y medio de pago DIAN
        # - Calcula fechas de vencimiento para créditos
        # - Retorna lista de formas de pago
        self.datos["payment_form"] = self._cargar_forma_pago()

        # ========================================================================
        # 7. DOCUMENTO EQUIVALENTE POS (PENDIENTE DE IMPLEMENTAR)
        # ========================================================================
        # TODO: Pendiente por definir
        # - Método: _cargar_datos_doc_equivalente_pos()
        # - Se debe implementar cuando se requiera soporte para documentos equivalentes POS
        # self.datos["equivalent_document_pos"] = self._cargar_datos_doc_equivalente_pos()

        # ========================================================================
        # 8. ORDEN DE COMPRA (PENDIENTE DE IMPLEMENTAR)
        # ========================================================================
        # TODO: Pendiente por definir
        # - Campo requerido: Documento.orden_de_compra (verificar si existe)
        # - Método: _cargar_info_orden_de_compra() (ya existe pero retorna placeholder)
        # - Cuando se implemente, descomentar:
        # if self.documento.orden_de_compra:
        #     self.datos["order_reference"] = self._cargar_info_orden_de_compra()

        # ========================================================================
        # 9-10. TOTALES LEGALES MONETARIOS Y CARGOS DE CABECERA (bolsas)
        # ========================================================================
        self.datos["legal_monetary_totals"] = self._cargar_totales()
        self._aplicar_allowance_charges_cabecera()

        # ========================================================================
        # 11. LÍNEAS DE DETALLE (ITEMS)
        # ========================================================================
        # Procesa cada item del documento y genera las líneas de detalle con:
        # - Información del producto (código, descripción, precio)
        # - Cantidades y unidades de medida
        # - Descuentos por item
        # - Impuestos por item (IVA, INC, ICUI, IBUA, Licor, Cigarrillo)
        # - Campos especiales (documento soporte, producto gratis)
        self.datos["invoice_lines"] = self._cargar_lineas_de_detalle()

        # ========================================================================
        # 12. IMPUESTOS TOTALES
        # ========================================================================
        # Agrupa y totaliza todos los impuestos del documento:
        # - Impuestos estándar (IVA, INC, ICUI) agrupados por tarifa/porcentaje
        # - IBUA agrupado por per_unit_amount (tarifa)
        # - Licores agrupados por tarifa
        # - Cigarrillo agrupado por tarifa
        #
        # Nota importante: Si no hay impuestos de cabecera, NO se reporta el grupo tax_totals
        # with_holding_tax_total: Lista vacía para retenciones (pendiente de implementar)
        tax_totals, with_holding_tax_total = self._cargar_impuestos_totales()
        if tax_totals:
            self.datos["tax_totals"] = tax_totals
            self.datos["with_holding_tax_total"] = with_holding_tax_total

        # ========================================================================
        # 13. SERIALIZACIÓN FINAL
        # ========================================================================
        # Convierte todos los objetos Decimal a float para serialización JSON
        # Faclatam espera números como float, no Decimal
        return convertir_decimal_a_serializable(self.datos)

    def _asignar_prefijo_nota(self, clase_doc) -> None:
        prefijo_facturacion, prefijo_bodega = (
            self._obtener_prefijos_base_nota_faclatam()
        )
        if clase_doc == TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA:
            self.datos["prefix"] = prefijo_faclatam_nota_credito_desde_facturacion(
                prefijo_facturacion, prefijo_bodega
            )
            return
        if clase_doc == TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA:
            self.datos["prefix"] = prefijo_faclatam_nota_debito_desde_facturacion(
                prefijo_facturacion, prefijo_bodega
            )
            return
        self.datos["prefix"] = self.documento.prefijo or ""

    def _asignar_lineas_nota(self, clase_doc) -> None:
        if clase_doc == TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA:
            self.datos["requested_monetary_totals"] = self._cargar_totales()
            self._aplicar_allowance_charges_cabecera()
            self.datos["debit_note_lines"] = self._cargar_lineas_de_detalle()
            return
        self.datos["legal_monetary_totals"] = self._cargar_totales()
        self._aplicar_allowance_charges_cabecera()
        self.datos["credit_note_lines"] = self._cargar_lineas_de_detalle()

    def _billing_reference_origen(self, factura_origen) -> Dict[str, Any]:
        billing_reference = {"number": str(factura_origen.numero_documento)}
        doc_electronico_origen = (
            factura_origen.documentos_electronicos.using(self._get_db())
            .order_by("-created_at")
            .first()
        )
        if doc_electronico_origen and doc_electronico_origen.cufe:
            billing_reference["uuid"] = doc_electronico_origen.cufe
        else:
            billing_reference["uuid"] = None

        fecha_ref = factura_origen.fecha
        if not fecha_ref:
            billing_reference["issue_date"] = None
        elif hasattr(fecha_ref, "strftime"):
            billing_reference["issue_date"] = fecha_ref.strftime("%Y-%m-%d")
        else:
            billing_reference["issue_date"] = fecha_ref
        return billing_reference

    def _motivo_discrepancia_nota(self):
        electronico = self.documento_electronico
        if electronico.motivo_nota_cd_dian:
            return electronico.motivo_nota_cd_dian
        if electronico.motivo_nota_ds_dian:
            return electronico.motivo_nota_ds_dian
        return electronico.motivo_nota_dian

    def _asignar_motivo_discrepancia_nota(self) -> None:
        motivo_nota = self._motivo_discrepancia_nota()
        if not motivo_nota:
            self.datos["discrepancyresponsecode"] = None
            self.datos["discrepancyresponsedescription"] = None
            return
        self.datos["discrepancyresponsecode"] = motivo_nota.codigo
        self.datos["discrepancyresponsedescription"] = motivo_nota.descripcion
        if motivo_nota.codigo == DocumentoInfo.MOTIVO_ANULACION_FACTURA_CODIGO:
            tipo = (
                DocumentoInfo.TIPO_OPERACION_NOTA_CRED_QUE_REFERENCIA_FACT_ID_FACLATAM
            )
            self.datos["type_operation"] = tipo

    def _asignar_referencia_y_motivo_nota(self) -> None:
        if not self.documento.factura_origen:
            return
        factura_origen = self.documento.factura_origen
        self.datos["billing_reference"] = self._billing_reference_origen(factura_origen)
        self._asignar_motivo_discrepancia_nota()

    def _cargar_datos_documento_notadc(self) -> Dict[str, Any]:
        """Carga y estructura todos los datos necesarios para enviar una Nota de Débito
        o Crédito con documento referenciado a Faclatam.

        Este método es similar a _cargar_datos_factura_venta_nacional pero incluye información
        adicional del documento referenciado:
        - billing_reference: Información del documento referenciado (número, UUID, fecha)
        - discrepancyresponsecode: Código del motivo de la nota
        - discrepancyresponsedescription: Descripción del motivo de la nota

        Returns:
            Dict con todos los datos estructurados y listos para serialización JSON

        Raises:
            DocumentoElectronicoResolucionNoEncontradaError: Si no se encuentra una resolución válida
        """
        self.datos = {}
        self.datos["number"] = self.documento.numero_documento
        self.datos["type_document_id"] = self._obtener_type_document_id()
        self.datos["type_operation"] = self._get_tipo_operacion_dian_faclatam_id_db()
        self.datos["date"] = self.documento.fecha.strftime("%Y-%m-%d")
        self.datos["time"] = self.documento.created_at.strftime("%H:%M:%S")

        clase_doc = self._get_clase_documento_db()
        self._asignar_prefijo_nota(clase_doc)
        self.datos["sendmail"] = False
        if self.documento.tercero:
            self.datos["sendmail"] = (
                TerceroEmail.objects.using(self._get_db())
                .filter(tercero=self.documento.tercero, envio_factura_electronica=True)
                .exists()
            )
        if self._es_documento_soporte():
            self.datos["seller"] = self._cargar_datos_cliente()
        else:
            self.datos["customer"] = self._cargar_datos_cliente()

        self._asignar_lineas_nota(clase_doc)
        tax_totals, with_holding_tax_total = self._cargar_impuestos_totales()
        if tax_totals:
            self.datos["tax_totals"] = tax_totals
            self.datos["with_holding_tax_total"] = with_holding_tax_total
        self._asignar_referencia_y_motivo_nota()
        return convertir_decimal_a_serializable(self.datos)

    def _es_documento_soporte(self) -> bool:
        """
        Verifica si el documento es un documento de soporte.
        """
        return (
            self._get_clase_documento_db() == TipoDocumentoConstants.CLASE_DOC_SOPORTE
        )

    def _es_documento_exportacion(self) -> bool:
        """Verifica si el documento es de exportación.

        Returns:
            True si el documento tiene información de exportación asociada
        """
        db = getattr(self.documento._state, "db", None) or "default"
        table_name = DocumentoExportacion._meta.db_table  # inm_documento_exportacion

        # Validar si la tabla existe en la BD que usa el documento (diagnóstico multi-BD)
        tabla_existe = False
        try:
            with connections[db].cursor() as cursor:
                cursor.execute(
                    """
                    SELECT 1 FROM information_schema.tables
                    WHERE table_schema = 'public' AND table_name = %s
                    """,
                    [table_name],
                )
                tabla_existe = cursor.fetchone() is not None
        except Exception as e:
            print(
                f"[_es_documento_exportacion] Error comprobando tabla en BD {db!r}: {e}"
            )
        print(
            f"[_es_documento_exportacion] BD={db!r} tabla {table_name!r} existe={tabla_existe}"
        )

        if not tabla_existe:
            return False

        return self.documento.documentos_exportaciones.using(db).exists()

    def _obtener_type_document_id(self) -> int:
        """
        Obtiene el type_document_id de Faclatam según la clase de documento

        Mapeo de clase_documento a type_document_id:
        - 1 = Factura Venta -> 1 (normal) o 2 (exportación)
        - 2 = NC Factura Venta -> 4 (Nota Crédito)
        - 3 = ND Factura Venta -> 5 (Nota Débito)
        - 7 = Doc.Soporte -> 11 (Documento Soporte Electrónico)
        - 8 = Nota Ajuste Doc.Soporte -> 13 (Nota de Ajuste al Documento Soporte Electrónico)

        Returns:
            int: ID del tipo de documento en Faclatam

        Raises:
            ValueError: Si la clase de documento no es válida para facturación electrónica
        """
        clase_doc = self._get_clase_documento_db()

        # Factura Venta (clase 1)
        if clase_doc == TipoDocumentoConstants.CLASE_FACTURA_VENTA:
            # Validar si es exportación
            if self._es_documento_exportacion():
                # Factura electrónica de venta - exportación (type_document_id = 2)
                return 2
            else:
                # Factura electrónica de Venta (type_document_id = 1)
                return 1

        # Nota Crédito Factura Venta (clase 2)
        elif clase_doc == TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA:
            # Nota Crédito (type_document_id = 4)
            return 4

        # Nota Débito Factura Venta (clase 3)
        elif clase_doc == TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA:
            # Nota Débito (type_document_id = 5)
            return 5

        # Documento Soporte (clase 7)
        elif clase_doc == TipoDocumentoConstants.CLASE_DOC_SOPORTE:
            # Documento Soporte Electrónico (type_document_id = 11)
            return DocumentoInfo.ID_TIPO_DOC_SOPORTE

        # Nota de Ajuste Documento Soporte (clase 8)
        elif clase_doc == TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE:
            # Nota de Ajuste al Documento Soporte Electrónico (type_document_id = 13)
            return DocumentoInfo.ID_TIPO_DOC_NOTA_AJUSTE_DOC_SOPORTE

        # Clases que no aplican para facturación electrónica
        elif clase_doc in [
            TipoDocumentoConstants.CLASE_FACTURA_COMPRA,  # 4
            TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,  # 5
            TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,  # 6
            TipoDocumentoConstants.CLASE_MOVIMIENTO,  # 10
            TipoDocumentoConstants.CLASE_COTIZACION_VENTA,  # 15
            TipoDocumentoConstants.CLASE_PEDIDO_VENTA,  # 16
            TipoDocumentoConstants.CLASE_REMISION_VENTA,  # 17
            TipoDocumentoConstants.CLASE_ORDEN_COMPRA,  # 21
        ]:
            raise ValueError(
                f"La clase de documento {clase_doc} ({TipoDocumentoConstants.get_clase_documento_display(clase_doc)}) "
                f"no es válida para facturación electrónica de venta"
            )

        # Clase desconocida
        else:
            raise ValueError(
                f"Clase de documento desconocida: {clase_doc}. "
                f"No se puede determinar el type_document_id para Faclatam"
            )

    def _cargar_responsabilidades_fiscales(
        self, es_persona_juridica: bool
    ) -> Dict[str, Any]:
        """Carga las responsabilidades fiscales (régimen y obligaciones) del tercero.

        Args:
            es_persona_juridica: True si es persona jurídica, False si es natural

        Returns:
            Dict con regimen_id_faclatam y obligaciones_id_faclatam
        """
        tercero = self.documento.tercero
        resultado = {
            "regimen_id_faclatam": None,
            "obligaciones_id_faclatam": None,
        }

        # Cargar obligaciones (responsabilidades DIAN)
        responsabilidad_codigo = None
        responsabilidad_faclatam_id = None

        self._asignar_responsabilidad_general_si_no_tiene(tercero)

        responsabilidades_nit = (
            TerceroResponsabilidadDian.objects.using(self._get_db())
            .filter(tercero=tercero.id)
            .select_related("responsabilidad")
            .order_by("responsabilidad__codigo")
        )

        for responsabilidad_item in responsabilidades_nit:
            # Si encuentra R-99-PN, no usar ninguna responsabilidad
            if (
                responsabilidad_item.responsabilidad.faclatam_id
                == DocumentoInfo.RESPONSABILIDAD_R99PN_NO_APLICA_ID_FACLATAM
            ):
                responsabilidad_codigo = None
                break

            # Tomar la primera responsabilidad con faclatam_id > 0
            if (
                responsabilidad_item.responsabilidad.faclatam_id
                and responsabilidad_item.responsabilidad.faclatam_id > 0
            ):
                responsabilidad_codigo = responsabilidad_item.responsabilidad.codigo
                responsabilidad_faclatam_id = (
                    responsabilidad_item.responsabilidad.faclatam_id
                )

        if responsabilidad_codigo:
            resultado["obligaciones_id_faclatam"] = responsabilidad_faclatam_id
        else:
            # Usar R-99-PN por defecto
            resultado["obligaciones_id_faclatam"] = (
                DocumentoInfo.RESPONSABILIDAD_R99PN_NO_APLICA_ID_FACLATAM
            )

        # Cargar responsable de IVA (solo para personas jurídicas)
        if es_persona_juridica:
            if tercero.responsable_de_iva:
                resultado["regimen_id_faclatam"] = int(
                    DocumentoInfo.RESPONSABLE_IVA_ID_FACLATAM
                )  # 48
            else:
                resultado["regimen_id_faclatam"] = int(
                    DocumentoInfo.NO_RESPONSABLE_IVA_ID_FACLATAM
                )  # 49

        return resultado

    def _asignar_responsabilidad_general_si_no_tiene(self, tercero: Tercero) -> None:
        """
        Asigna R-99-PN al tercero cuando no tiene responsabilidades DIAN.
        """
        db_alias = self._get_db()
        tiene_responsabilidades = (
            TerceroResponsabilidadDian.objects.using(db_alias)
            .filter(tercero=tercero.id)
            .exists()
        )
        if tiene_responsabilidades:
            return

        responsabilidad_general = (
            DianResponsabilidad.objects.using(db_alias)
            .filter(
                codigo=DocumentoInfo.RESPONSABILIDAD_R99PN_NO_APLICA_CODIGO,
                activo=True,
            )
            .first()
        )
        if not responsabilidad_general:
            return

        TerceroResponsabilidadDian.objects.using(db_alias).get_or_create(
            tercero=tercero,
            responsabilidad=responsabilidad_general,
        )

    def _cargar_tipo_impuesto_dian(self, tercero: Tercero) -> Optional[int]:
        """
        Carga el tipo de impuesto DIAN del tercero, usando ZZ si no tiene .
        """
        self._asignar_tipo_impuesto_general_si_no_tiene(tercero)

        tipos_impuesto = (
            TerceroTipoDeImpuestoDian.objects.using(self._get_db())
            .filter(tercero=tercero.id)
            .select_related("tipo_de_impuesto")
            .order_by("tipo_de_impuesto__codigo")
        )
        for tipo_item in tipos_impuesto:
            if tipo_item.tipo_de_impuesto.faclatam_id:
                return tipo_item.tipo_de_impuesto.faclatam_id

        return DocumentoInfo.IMPUESTO_NO_APLICA_ID_FACLATAM

    def _asignar_tipo_impuesto_general_si_no_tiene(self, tercero: Tercero) -> None:
        """
        Asigna ZZ al tercero cuando no tiene tipos de impuesto DIAN.
        """
        db_alias = self._get_db()
        tiene_tipos_impuesto = (
            TerceroTipoDeImpuestoDian.objects.using(db_alias)
            .filter(tercero=tercero.id)
            .exists()
        )
        if tiene_tipos_impuesto:
            return

        tipo_impuesto_general = (
            DianTipoDeImpuesto.objects.using(db_alias)
            .filter(codigo=DocumentoInfo.IMPUESTO_NO_APLICA)
            .first()
        )
        if not tipo_impuesto_general:
            return

        TerceroTipoDeImpuestoDian.objects.using(db_alias).get_or_create(
            tercero=tercero,
            tipo_de_impuesto=tipo_impuesto_general,
        )

    def _obtener_dv_tercero(self, tercero: Tercero) -> int | str:
        """
        DV del tercero para Faclatam: BD o cálculo DIAN si aplica NIT/cédula.
        """
        if tercero.digito_verificacion:
            return int(tercero.digito_verificacion)
        tipo = tercero.tipo_identificacion
        if not tipo:
            return ""
        codigo_dian = str(tipo.codigo_dian or "").strip()
        if codigo_dian not in CODIGOS_DIAN_CON_DV and tipo.faclatam_id != 6:
            return ""
        nit_digits = re.sub(r"\D", "", str(tercero.identificacion or ""))
        dv = calcular_dv_nit(nit_digits)
        return int(dv) if dv else ""

    def _primer_telefono_tercero(self, tercero):
        telefono_obj = tercero.telefonos_tercero.using(self._get_db()).first()
        return telefono_obj.telefono if telefono_obj else None

    def _primer_email_tercero(self, tercero):
        email_obj = tercero.emails_tercero.using(self._get_db()).first()
        return email_obj.email if email_obj else None

    @staticmethod
    def _pais_del_tercero(tercero):
        ciudad = tercero.ciudad
        if ciudad and ciudad.region and ciudad.region.pais:
            return ciudad.region.pais
        return None

    @staticmethod
    def _asignar_tipo_identificacion_faclatam(customer, tercero) -> None:
        tipo = tercero.tipo_identificacion
        if not tipo or not tipo.faclatam_id:
            raise ValueError(
                "El ID del tipo de identificación de Faclatam no está "
                f"definido para el tercero {tercero.id}"
            )
        customer["type_document_identification_id"] = tipo.faclatam_id

    @staticmethod
    def _asignar_organizacion_y_municipio(customer, tercero) -> None:
        tipo = tercero.tipo_identificacion
        if tipo and tipo.requiere_nombre_completo:
            customer["type_organization_id"] = DocumentoInfo.PERSONA_NATURAL
        else:
            customer["type_organization_id"] = DocumentoInfo.PERSONA_JURIDICA

        if tercero.ciudad and tercero.ciudad.faclatam_id:
            customer["municipality_id"] = tercero.ciudad.faclatam_id
        else:
            customer["municipality_id"] = None

    @staticmethod
    def _asignar_country_id_faclatam(customer, pais) -> None:
        if pais.faclatam_id:
            customer["country_id"] = pais.faclatam_id
            return
        if pais.codigo_iso == "CO":
            customer["country_id"] = 46
            return
        raise ValueError(
            "El país del cliente no tiene definido el ID de "
            f"Faclatam: {pais.descripcion}"
        )

    def _completar_pais_cliente(self, customer, tercero) -> None:
        clase_doc = self._get_clase_documento_db()
        es_soporte = clase_doc in (
            TipoDocumentoConstants.CLASE_DOC_SOPORTE,
            TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE,
        )
        pais = self._pais_del_tercero(tercero)
        if es_soporte:
            if pais:
                self._asignar_country_id_faclatam(customer, pais)
            else:
                customer["country_id"] = 46
            return

        if pais is None or pais.codigo_iso == "CO":
            return

        customer.pop("municipality_id", None)
        customer["municipality_name"] = (
            tercero.ciudad.descripcion if tercero.ciudad else None
        )
        customer["state_name"] = None
        if pais.faclatam_id:
            customer["country_id"] = pais.faclatam_id

    def _cargar_datos_cliente(self) -> Dict[str, Any]:
        """Carga los datos del cliente/tercero.

        Returns:
            Dict con los datos del cliente
        """
        if not self.documento.tercero:
            return {}

        tercero = self.documento.tercero
        nombre = tercero.nombre_persona_o_empresa or tercero.descripcion or ""
        customer = {
            "identification_number": tercero.identificacion,
            "dv": self._obtener_dv_tercero(tercero),
            "name": nombre[:120],
            "phone": self._primer_telefono_tercero(tercero),
            "address": tercero.direccion or "",
            "email": self._primer_email_tercero(tercero),
            "merchant_registration": "0000000-00",
        }
        self._asignar_tipo_identificacion_faclatam(customer, tercero)
        self._asignar_organizacion_y_municipio(customer, tercero)
        es_persona_juridica = (
            customer["type_organization_id"] == DocumentoInfo.PERSONA_JURIDICA
        )
        responsabilidades = self._cargar_responsabilidades_fiscales(es_persona_juridica)
        customer["type_regime_id"] = responsabilidades.get("regimen_id_faclatam")
        customer["tax_id"] = self._cargar_tipo_impuesto_dian(tercero)
        customer["type_liability_id"] = responsabilidades.get(
            "obligaciones_id_faclatam"
        )
        self._completar_pais_cliente(customer, tercero)
        return customer

    def _cargar_forma_pago(self) -> List[Dict[str, Any]]:
        """Carga los datos de la forma de pago.

        Validaciones:
        - En la cabecera o si es con forma de pago múltiple, debe estar pagado
        - Cada forma de pago debe tener asociado un método de pago dian y un medio de pago dian
        - Cuando el método de pago es contado, debe reportar medio de pago
        - Si es a crédito, se debe reportar la fecha de vencimiento (fecha factura + días de plazo)

        Returns:
            Lista de diccionarios con los datos de las formas de pago
        """
        payment_forms = []

        # Verificar si requiere pago múltiple
        requiere_pago_multiple = self.documento.forma_pago_requiere_pago_multiple()

        # Si es pago múltiple, validar que esté pagado
        if requiere_pago_multiple:
            if self.documento.estado_pago != EstadoPagoChoices.PAGADO:
                raise ValueError(
                    "El documento con forma de pago múltiple debe estar pagado para enviar facturación electrónica"
                )

            # Obtener formas de pago desde DocumentoPago
            documentos_pagos = (
                self.documento.documentos_pagos.using(self._get_db())
                .select_related("forma_pago", "forma_pago__medio_pago_dian")
                .all()
            )
            if not documentos_pagos.exists():
                raise ValueError(
                    "El documento con forma de pago múltiple debe tener al menos un pago registrado"
                )

            for documento_pago in documentos_pagos:
                payment_form = self._procesar_forma_pago(
                    documento_pago.forma_pago, documento_pago.valor_pago
                )
                if payment_form:
                    payment_forms.append(payment_form)

        else:
            # Forma de pago única desde la cabecera
            if not self.documento.forma_de_pago:
                raise ValueError(
                    _("El documento debe tener una forma de pago asignada")
                )

            payment_form = self._procesar_forma_pago(
                self.documento.forma_de_pago, self.documento.tot_gran_total
            )
            if payment_form:
                payment_forms.append(payment_form)

        return payment_forms

    def _procesar_forma_pago(
        self, forma_pago: FormaDePago, valor_pago: Optional[Decimal] = None
    ) -> Optional[Dict[str, Any]]:
        """Procesa una forma de pago individual y retorna sus datos.

        Args:
            forma_pago: Instancia de FormaDePago
            valor_pago: Valor del pago (opcional)

        Returns:
            Dict con los datos de la forma de pago o None si no es válida
        """
        payment_form = {}

        # Validar que tenga método de pago dian
        if (
            not forma_pago.metodo_pago_dian
            or forma_pago.metodo_pago_dian == ValoresMetodoDePagoDian.SIN_DEFINIR
        ):
            raise ValueError(
                f"La forma de pago '{forma_pago.descripcion}' debe tener un método de pago DIAN definido"
            )

        payment_form["payment_form_id"] = forma_pago.metodo_pago_dian

        # Validar que tenga medio de pago dian (obligatorio para todos los métodos)
        if not forma_pago.medio_pago_dian:
            raise ValueError(
                f"La forma de pago '{forma_pago.descripcion}' debe tener un medio de pago DIAN asociado"
            )

        if not forma_pago.medio_pago_dian.faclatam_id:
            raise ValueError(
                f"El medio de pago DIAN '{forma_pago.medio_pago_dian.descripcion}' debe tener un faclatam_id definido"
            )

        # Validar cuando es contado: debe reportar medio de pago
        # Para contado, el medio de pago es obligatorio y debe estar reportado
        if forma_pago.metodo_pago_dian == ValoresMetodoDePagoDian.CONTADO:
            # El medio de pago ya está validado arriba, se reporta aquí
            payment_form["payment_method_id"] = forma_pago.medio_pago_dian.faclatam_id

        # Si es crédito, calcular fecha de vencimiento
        elif forma_pago.metodo_pago_dian == ValoresMetodoDePagoDian.CREDITO:
            # Para crédito, también se reporta el medio de pago
            payment_form["payment_method_id"] = forma_pago.medio_pago_dian.faclatam_id
            # Obtener el primer plazo para calcular días
            primer_plazo = forma_pago.plazos.using(self._get_db()).first()
            if not primer_plazo:
                raise ValueError(
                    f"La forma de pago '{forma_pago.descripcion}' es a crédito pero no tiene plazos definidos"
                )

            # Calcular fecha de vencimiento: fecha factura + días de plazo
            fecha_vencimiento = self.documento.fecha + timedelta(
                days=primer_plazo.plazo
            )
            payment_form["payment_due_date"] = fecha_vencimiento.strftime("%Y-%m-%d")
            payment_form["duration_measure"] = (
                int(primer_plazo.plazo)
                if isinstance(primer_plazo.plazo, (int, Decimal))
                else primer_plazo.plazo
            )

        return payment_form

    def _cargar_datos_doc_equivalente_pos(self) -> None:
        """Carga los datos del documento equivalente POS si aplica.

        TODO: Pendiente de implementar
        - Determinar qué campos se requieren para documentos equivalentes POS
        - Verificar si Documento tiene relación o campos relacionados con POS
        - Implementar la lógica de carga de datos
        """
        pass

    def _cargar_info_orden_de_compra(self) -> Dict[str, Any]:
        """Carga la información de la orden de compra.

        TODO: Pendiente de implementar completamente
        - Verificar si Documento.orden_de_compra existe y qué tipo de dato es
        - Determinar qué campos adicionales se requieren (número, fecha, etc.)
        - Implementar la estructura completa del dict de retorno

        Returns:
            Dict con los datos de la orden de compra (actualmente placeholder)
        """
        return {"order_reference": self.documento.orden_de_compra}

    def _sumar_base_items_line_extension(self) -> Decimal:
        """
        Suma tot_base de ítems (base de líneas, sin bolsas).
        """
        total = Decimal("0")
        for item in self._items_para_facturacion_electronica():
            total += item.tot_base or Decimal("0")
        return total

    def _aplicar_allowance_charges_cabecera(self) -> None:
        cargos_cabecera = self._cargar_cargos_descuentos()
        if cargos_cabecera:
            self.datos["allowance_charges"] = cargos_cabecera

    def _cargar_cargos_descuentos(self) -> list:
        """
        Cargos de cabecera: INC BOLSAS y FLETE cuando aplican.
        """
        cargos: list = []
        valor_bolsas = self.documento.valor_total_bolsas or Decimal("0")
        if valor_bolsas > Decimal("0"):
            valor_float = float(valor_bolsas)
            cargos.append(
                {
                    # Apidian exige discount_id o type_discount_id; id 3 (recargo 02) no existe
                    # en todas las instancias. discount_id 12 pasa validación con charge_indicator.
                    "discount_id": DocumentoInfo.DESCUENTO_ID_FACLATAM,
                    "charge_indicator": DocumentoInfo.INDICADOR_CARGO_FACLATAM,
                    "allowance_charge_reason": "INC BOLSAS",
                    "amount": valor_float,
                    "base_amount": valor_float,
                    "multiplier_factor_numeric": 0.0,
                }
            )

        valor_flete = Decimal(str(self.documento.valor_flete or 0))
        if valor_flete > Decimal("0"):
            valor_float = float(valor_flete)
            cargos.append(
                {
                    "discount_id": DocumentoInfo.DESCUENTO_ID_FACLATAM,
                    "charge_indicator": DocumentoInfo.INDICADOR_CARGO_FACLATAM,
                    "allowance_charge_reason": "FLETE",
                    "amount": valor_float,
                    "base_amount": valor_float,
                    "multiplier_factor_numeric": 0.0,
                }
            )
        return cargos

    def _cargar_descuento_total(self) -> Decimal:
        """Descuentos de cabecera para AllowanceTotalAmount (FAU08 / FAU14).

        Los descuentos de ítem (`DocumentoItem.tot_descuento` /
        `Documento.tot_descuento`) ya van en `invoice_lines.allowance_charges` y están
        neteados en `tot_base` (`line_extension_amount`). Volver a ponerlos aquí hace
        que la DIAN reste dos veces el descuento (FAU14) y no cuadre con
        allowance_charges de cabecera (FAU08).
        """
        total = Decimal("0")
        for cargo in self._cargar_cargos_descuentos():
            if cargo.get("charge_indicator") is False:
                total += Decimal(str(cargo.get("amount") or 0))
        return total

    def _cargar_cargos_total(self) -> Decimal:
        """
        Total de cargos de cabecera (bolsas + flete).
        """
        bolsas = self.documento.valor_total_bolsas or Decimal("0")
        flete = Decimal(str(self.documento.valor_flete or 0))
        return bolsas + flete

    def _cargar_totales(self) -> Dict[str, Any]:
        """Carga los totales legales del documento.

        Reglas:
        - tax_exclusive_amount (FAU04): suma de tot_base por línea con impuesto (IVA/INC/etc.).
          Una sola base por línea aunque haya IVA + INC; ítems sin impuesto no aportan.
        - line_extension_amount: Suma de tot_base (alineado con invoice_lines; ya neto de desc. línea)
        - tax_inclusive_amount: tot_gran_total menos bolsas (DIAN: bruto + tributos, sin cargos globales)
        - allowance_total_amount: Solo descuentos de cabecera (no los de línea; FAU08/FAU14)
        - charge_total_amount: bolsas + flete (cargos de cabecera)
        - payable_amount: tot_gran_total (= line_extension + impuestos - desc.cabecera + cargos)

        Returns:
            Dict con los totales legales
        """
        legal_monetary_totals = {}

        # Verificar si el documento tiene IVA o INC
        tiene_iva_o_inc = (self.documento.tot_valor_iva or Decimal("0")) > Decimal(
            "0"
        ) or (self.documento.tot_valor_inc or Decimal("0")) > Decimal("0")

        # FAU04: TaxExclusiveAmount = suma de bases imponibles por línea (una vez por ítem).
        # Si la línea tiene IVA e INC sobre la misma base, no duplicar taxable_amount.
        tax_exclusive = Decimal("0")
        if tiene_iva_o_inc:
            for item in self._items_para_facturacion_electronica():
                if not self._cargar_impuestos_items(item):
                    continue
                tax_exclusive += Decimal(str(item.tot_base or 0))

        legal_monetary_totals["tax_exclusive_amount"] = float(tax_exclusive)

        # line_extension_amount: suma de tot_base (coherente con invoice_lines; bolsas van en cargo)
        line_extension = self._sumar_base_items_line_extension()
        legal_monetary_totals["line_extension_amount"] = float(line_extension)

        # tax_inclusive_amount: bruto + tributos SIN cargos globales (FAU06).
        # tot_gran_total incluye bolsas/flete, así que se restan; el cargo entra en payable (FAU14).
        tot_gran_total = self.documento.tot_gran_total or Decimal("0")
        cargos_globales = self._cargar_cargos_total()
        legal_monetary_totals["tax_inclusive_amount"] = float(
            tot_gran_total - cargos_globales
        )

        # allowance_total_amount: solo descuentos de cabecera (FAU08/FAU14)
        descuento_total = self._cargar_descuento_total()
        legal_monetary_totals["allowance_total_amount"] = str(descuento_total)

        # charge_total_amount: Total de cargos de la cabecera
        cargos_total = self._cargar_cargos_total()
        legal_monetary_totals["charge_total_amount"] = str(cargos_total)

        # payable_amount: Total a pagar (ya neto de descuentos de línea en tot_gran_total)
        payable_amount = self.documento.tot_gran_total or Decimal("0")
        legal_monetary_totals["payable_amount"] = float(payable_amount)

        return legal_monetary_totals

    def _sumar_impuesto_ajustable(
        self, item, total, items, index, impuesto_sumado, *, campo, campo_base, tipo
    ):
        valor = getattr(item, campo)
        if not valor or valor <= Decimal("0"):
            return total, impuesto_sumado
        base = getattr(item, campo_base)
        if not impuesto_sumado and base:
            total += Decimal(str(base))
        total += Decimal(str(valor))
        items.append(
            {
                "index": index,
                "tipo_impuesto": tipo,
                "valor": Decimal(str(valor)),
                "item": item,
            }
        )
        return total, True

    @staticmethod
    def _sumar_base_sin_iva_inc(item, total):
        if item.tot_base and item.tot_base > Decimal("0"):
            return total + Decimal(str(item.tot_base))
        if item.precio_total:
            return total + Decimal(str(item.precio_total))
        return total

    def _acumular_item_ajuste(self, item, total, items, index):
        total, impuesto_sumado = self._sumar_impuesto_ajustable(
            item,
            total,
            items,
            index,
            False,
            campo="tot_valor_iva",
            campo_base="tot_base",
            tipo="iva",
        )
        total, impuesto_sumado = self._sumar_impuesto_ajustable(
            item,
            total,
            items,
            index,
            impuesto_sumado,
            campo="tot_valor_inc",
            campo_base="tot_base_inc",
            tipo="inc",
        )
        if impuesto_sumado:
            return total
        return self._sumar_base_sin_iva_inc(item, total)

    @staticmethod
    def _aplicar_un_ajuste_impuesto(item_impuesto, diferencia):
        item = item_impuesto["item"]
        es_iva = item_impuesto["tipo_impuesto"] == "iva"
        valor = Decimal(str(item.tot_valor_iva if es_iva else item.tot_valor_inc))
        if diferencia > 0:
            valor += Decimal("1")
            diferencia -= Decimal("1")
        else:
            valor -= Decimal("1")
            diferencia += Decimal("1")
        if es_iva:
            item.tot_valor_iva = valor
        else:
            item.tot_valor_inc = valor
        return diferencia

    def _ajustar_valor_impuesto_item(self) -> None:
        """Ajusta el valor del IVA/INC para evitar una diferencia de +-2 que calcula la
        DIAN y rechaza la factura.

        La DIAN compara el valor total del documento vs la sumatoria de los valores del item (base + impuesto).
        La diferencia se da cuando la cantidad de decimales es cero, y hay varios items, al redondear el valor
        del impuesto, por la pérdida de decimales da una diferencia mayor a +-2.

        El ajuste solo se realiza si la cantidad de decimales de totales es cero.
        La función se encarga de revisar si la sumatoria de la base y el impuesto de los items da una diferencia
        mayor de +-2, y ajusta el valor del IVA/INC para que la diferencia sea solo +-2.

        Proceso:
        1. Verifica si cantidad_decimales == 0 (si no existe el campo, se omite esta validación)
        2. Calcula el total del documento sumando: cargos + bolsas + (base + impuestos de cada item)
        3. Compara con tot_gran_total del documento
        4. Si la diferencia está entre 2 y 20, ajusta los impuestos IVA/INC
        5. Ajusta de a 1 unidad, empezando por los impuestos de mayor valor
        6. Modifica directamente los campos tot_valor_iva o tot_valor_inc de los items

        Nota: Este método modifica los valores de los items en memoria. Los cambios se reflejarán
        cuando se serialicen los datos para enviar a Faclatam.
        """
        total_doc_calculado = Decimal("0") + self._cargar_cargos_total()
        items_con_impuestos = []
        for index, item in enumerate(self._items_para_facturacion_electronica()):
            total_doc_calculado = self._acumular_item_ajuste(
                item, total_doc_calculado, items_con_impuestos, index
            )

        diferencia = Decimal(str(self.documento.tot_gran_total)) - total_doc_calculado
        if not (2 < abs(diferencia) <= 20):
            return

        items_con_impuestos.sort(key=lambda x: x["valor"], reverse=True)
        for item_impuesto in items_con_impuestos:
            if abs(diferencia) <= 2:
                break
            diferencia = self._aplicar_un_ajuste_impuesto(item_impuesto, diferencia)

    def _cargar_detalle_descuentos(self, item) -> List[Dict[str, Any]]:
        """
        Carga los descuentos del item

        Basado en la especificación:
        - discount_id: DESCUENTO_ID_FACLATAM = 12
        - charge_indicator: INDICADOR_DESCUENTO_FACLATAM = False
        - allowance_charge_reason: "(sin registrar)"
        - amount: total_descuento (item.tot_descuento)
        - base_amount: precio_total (item.precio_total)

        Args:
            item: Instancia de DocumentoItem

        Returns:
            Lista con los descuentos del item
        """
        allowance_charges = []

        # Solo agregar si hay descuento
        if item.tot_descuento and item.tot_descuento > Decimal("0"):
            allowance_charges.append(
                {
                    "discount_id": DocumentoInfo.DESCUENTO_ID_FACLATAM,  # 12
                    "charge_indicator": DocumentoInfo.INDICADOR_DESCUENTO_FACLATAM,  # False
                    "allowance_charge_reason": DocumentoInfo.DESCUENTO_DESC,  # "(sin registrar)"
                    "amount": float(item.tot_descuento),
                    "base_amount": float(item.precio_total or Decimal("0")),
                }
            )

        return allowance_charges

    def _cargar_impuestos_items(self, item: "DocumentoItem") -> List[Dict[str, Any]]:
        """Carga y procesa todos los impuestos aplicables a un item del documento.

        Este método es el punto de entrada principal para procesar los impuestos de un item.
        Coordina el procesamiento de todos los tipos de impuestos posibles:
        - IVA (Impuesto al Valor Agregado)
        - INC/ICO (Impuesto Nacional al Consumo)
        - ICUI (Impuesto al Consumo de Uniformes e Implementos)
        - IBUA (Impuesto a las Bebidas y Alcoholes)
        - Licor (Impuesto al Consumo de Licores)
        - Cigarrillo (Impuesto al Consumo de Cigarrillos)

        Proceso:
        1. Verifica si el item tiene IVA o INC (necesario para calcular campos en licor/cigarrillo)
        2. Procesa cada tipo de impuesto mediante métodos especializados
        3. Agrega solo los impuestos que aplican (valor > 0) a la lista de retorno
        4. Retorna la lista completa de impuestos del item

        Nota importante:
        - Los impuestos de Licor y Cigarrillo requieren saber si hay IVA/INC para calcular
          correctamente el `taxable_amount` y `percent`
        - Cada impuesto se procesa de forma independiente y solo se incluye si tiene valor > 0

        Args:
            item: Instancia de DocumentoItem a procesar

        Returns:
            List[Dict[str, Any]]: Lista de diccionarios, cada uno representa un impuesto del item.
                                 Cada diccionario contiene:
                                 - tax_id: ID del impuesto en Faclatam
                                 - tax_amount: Valor del impuesto
                                 - taxable_amount: Base imponible
                                 - percent: Porcentaje de tarifa (si aplica)
                                 - unit_measure_id: ID de unidad de medida (si aplica)
                                 - per_unit_amount: Valor por unidad (si aplica)
                                 - base_unit_measure: Cantidad base (si aplica)

        Ejemplo de retorno:
            [
                {
                    "tax_id": 1,
                    "tax_amount": 19000.0,
                    "taxable_amount": 100000.0,
                    "percent": 19.0
                },
                {
                    "tax_id": 21,
                    "tax_amount": 5000.0,
                    "taxable_amount": 100000.0,
                    "percent": 0.0,
                    "unit_measure_id": 767,
                    "per_unit_amount": 50.0
                }
            ]
        """
        tax_totals = []

        # ========================================================================
        # PASO 1: VERIFICAR PRESENCIA DE IVA O INC
        # ========================================================================
        # Esta verificación es necesaria porque los impuestos de Licor y Cigarrillo
        # calculan sus campos de manera diferente según si hay IVA/INC presente
        tiene_iva_o_inc = (
            item.tot_valor_iva and item.tot_valor_iva > Decimal("0")
        ) or (item.tot_valor_inc and item.tot_valor_inc > Decimal("0"))

        # ========================================================================
        # PASO 2: PROCESAR CADA TIPO DE IMPUESTO
        # ========================================================================
        # Cada método especializado procesa un tipo de impuesto específico
        # y retorna None si no aplica o un diccionario con los datos del impuesto

        # IVA (Impuesto al Valor Agregado)
        # tax_id: 1
        iva_tax = self._procesar_iva_item(item)
        if iva_tax:
            tax_totals.append(iva_tax)

        # INC/ICO (Impuesto Nacional al Consumo)
        # tax_id: 4
        inc_tax = self._procesar_inc_item(item)
        if inc_tax:
            tax_totals.append(inc_tax)

        # ICUI (Impuesto al Consumo de Uniformes e Implementos)
        # tax_id: 22
        icui_tax = self._procesar_icui_item(item)
        if icui_tax:
            tax_totals.append(icui_tax)

        # IBUA (Impuesto a las Bebidas y Alcoholes)
        # tax_id: 21
        ibua_tax = self._procesar_ibua_item(item)
        if ibua_tax:
            tax_totals.append(ibua_tax)

        # Licor (Impuesto al Consumo de Licores)
        # tax_id: 19
        # Requiere información sobre IVA/INC para calcular taxable_amount
        licor_tax = self._procesar_licor_item(item, tiene_iva_o_inc)
        if licor_tax:
            tax_totals.append(licor_tax)

        # Cigarrillo (Impuesto al Consumo de Cigarrillos)
        # tax_id: 19 (mismo que Licor)
        # Requiere información sobre IVA/INC para calcular taxable_amount y percent
        cigarrillo_tax = self._procesar_cigarrillo_item(item, tiene_iva_o_inc)
        if cigarrillo_tax:
            tax_totals.append(cigarrillo_tax)

        return tax_totals

    def _procesar_iva_item(self, item: "DocumentoItem") -> Optional[Dict[str, Any]]:
        """
        Procesa el impuesto IVA (Impuesto al Valor Agregado) de un item.

        El IVA es el impuesto más común en facturación electrónica. Se calcula sobre la base
        imponible del item aplicando un porcentaje específico.

        Campos procesados:
        - tax_id: 1 (ID fijo de IVA en Faclatam según DocumentoInfo.IVA_CODIGO = "01")
        - tax_amount: Valor total del IVA (DocumentoItem.tot_valor_iva)
        - taxable_amount: Base imponible sobre la cual se calcula el IVA (DocumentoItem.tot_base)
        - percent: Porcentaje de tarifa del IVA (DocumentoItem.impuesto_iva_porcentaje)

        Validación:
        - Solo se procesa si tot_valor_iva existe y es mayor a 0
        - Si no aplica, retorna None y no se incluye en la lista de impuestos

        Args:
            item: Instancia de DocumentoItem a procesar

        Returns:
            Optional[Dict[str, Any]]: Diccionario con los datos del impuesto IVA si aplica,
                                     None si el item no tiene IVA o el valor es 0.
                                     Estructura:
                                     {
                                         "tax_id": 1,
                                         "tax_amount": float,
                                         "taxable_amount": float,
                                         "percent": float
                                     }

        Fuentes de datos:
        - tot_valor_iva: DocumentoItem.tot_valor_iva
        - tot_base: DocumentoItem.tot_base (base imponible del IVA)
        - impuesto_iva_porcentaje: DocumentoItem.impuesto_iva_porcentaje
        """
        # Validar que el item tenga IVA con valor mayor a 0
        if not (item.tot_valor_iva and item.tot_valor_iva > Decimal("0")):
            return None

        return {
            "tax_id": 1,  # ID fijo de IVA en Faclatam
            "tax_amount": float(item.tot_valor_iva),  # Valor total del IVA
            "taxable_amount": float(item.tot_base or Decimal("0")),  # Base imponible
            "percent": (
                float(item.impuesto_iva_porcentaje)
                if item.impuesto_iva_porcentaje
                else 0.0
            ),  # Porcentaje de tarifa
        }

    def _procesar_inc_item(self, item: "DocumentoItem") -> Optional[Dict[str, Any]]:
        """
        Procesa el impuesto INC/ICO (Impuesto Nacional al Consumo) de un item.

        El INC es un impuesto especial que se aplica a ciertos productos de consumo.
        Tiene su propia base imponible (tot_base_inc) diferente a la base del IVA.

        Campos procesados:
        - tax_id: 4 (ID fijo de INC en Faclatam según DocumentoInfo.ICO_CODIGO = "04")
        - tax_amount: Valor total del INC (DocumentoItem.tot_valor_inc)
        - taxable_amount: Base imponible específica del INC (DocumentoItem.tot_base_inc)
        - percent: Porcentaje de tarifa del INC (DocumentoItem.impuesto_inc_porcentaje)

        Diferencia con IVA:
        - El INC tiene su propia base imponible (tot_base_inc) que puede ser diferente
          a la base del IVA (tot_base)
        - Se calcula de forma independiente al IVA

        Validación:
        - Solo se procesa si tot_valor_inc existe y es mayor a 0
        - Si no aplica, retorna None y no se incluye en la lista de impuestos

        Args:
            item: Instancia de DocumentoItem a procesar

        Returns:
            Optional[Dict[str, Any]]: Diccionario con los datos del impuesto INC si aplica,
                                     None si el item no tiene INC o el valor es 0.
                                     Estructura:
                                     {
                                         "tax_id": 4,
                                         "tax_amount": float,
                                         "taxable_amount": float,
                                         "percent": float
                                     }

        Fuentes de datos:
        - tot_valor_inc: DocumentoItem.tot_valor_inc
        - tot_base_inc: DocumentoItem.tot_base_inc (base imponible específica del INC)
        - impuesto_inc_porcentaje: DocumentoItem.impuesto_inc_porcentaje
        """
        # Validar que el item tenga INC con valor mayor a 0
        if not (item.tot_valor_inc and item.tot_valor_inc > Decimal("0")):
            return None

        return {
            "tax_id": 4,  # ID fijo de INC/ICO en Faclatam
            "tax_amount": float(item.tot_valor_inc),  # Valor total del INC
            "taxable_amount": float(
                item.tot_base_inc or Decimal("0")
            ),  # Base imponible específica del INC
            "percent": (
                float(item.impuesto_inc_porcentaje)
                if item.impuesto_inc_porcentaje
                else 0.0
            ),  # Porcentaje de tarifa
        }

    def _procesar_icui_item(self, item: "DocumentoItem") -> Optional[Dict[str, Any]]:
        """Procesa el impuesto ICUI (Impuesto al Consumo de Uniformes e Implementos) de
        un item.

        El ICUI es un impuesto especial que se aplica a uniformes e implementos de trabajo.
        Utiliza la base del IVA (tot_base) como base imponible y tiene una tarifa específica.

        Campos procesados:
        - tax_id: 22 (ID fijo de ICUI en Faclatam según DocumentoInfo.ICUI_ID_FACLATAM)
        - tax_amount: Valor total del ICUI (DocumentoItem.icui_valor)
        - taxable_amount: Base imponible (usa la base del IVA: DocumentoItem.tot_base)
        - percent: Tarifa del ICUI (DocumentoItem.icui_tarifa)

        Características:
        - Utiliza la misma base que el IVA (tot_base)
        - Tiene su propia tarifa (icui_tarifa) que puede ser diferente al IVA
        - Se calcula de forma independiente al IVA

        Validación:
        - Solo se procesa si icui_valor existe y es mayor a 0
        - Si no aplica, retorna None y no se incluye en la lista de impuestos

        Args:
            item: Instancia de DocumentoItem a procesar

        Returns:
            Optional[Dict[str, Any]]: Diccionario con los datos del impuesto ICUI si aplica,
                                     None si el item no tiene ICUI o el valor es 0.
                                     Estructura:
                                     {
                                         "tax_id": 22,
                                         "tax_amount": float,
                                         "taxable_amount": float,
                                         "percent": float
                                     }

        Fuentes de datos:
        - icui_valor: DocumentoItem.icui_valor
        - tot_base: DocumentoItem.tot_base (base imponible, misma que IVA)
        - icui_tarifa: DocumentoItem.icui_tarifa
        """
        # Validar que el item tenga ICUI con valor mayor a 0
        if not (item.icui_valor and item.icui_valor > Decimal("0")):
            return None

        return {
            "tax_id": DocumentoInfo.ICUI_ID_FACLATAM,  # 22
            "tax_amount": float(item.icui_valor),  # Valor total del ICUI
            "taxable_amount": float(
                item.tot_base or Decimal("0")
            ),  # Base imponible (misma que IVA)
            "percent": (
                float(item.icui_tarifa) if item.icui_tarifa else 0.0
            ),  # Tarifa del ICUI
        }

    def _procesar_ibua_item(self, item: "DocumentoItem") -> Optional[Dict[str, Any]]:
        """
        Procesa el impuesto IBUA (Impuesto a las Bebidas y Alcoholes) de un item.

        El IBUA es un impuesto especial que se calcula por unidad de medida. A diferencia de
        otros impuestos que usan porcentajes, el IBUA se calcula multiplicando una tarifa
        por unidad por la cantidad de unidades.

        Campos procesados:
        - tax_id: 21 (ID fijo de IBUA en Faclatam según DocumentoInfo.IBUA_ID_FACLATAM)
        - tax_amount: Valor total del IBUA (DocumentoItem.ibua_valor)
        - taxable_amount: Base imponible (DocumentoItem.tot_base)
        - percent: Siempre 0.0 (el IBUA no usa porcentaje, usa tarifa por unidad)
        - unit_measure_id: ID de Faclatam de la unidad de medida (opcional, si existe)
        - per_unit_amount: Tarifa por unidad del IBUA (DocumentoItem.ibua_tarifa, opcional)

        Características especiales:
        - No usa porcentaje (percent siempre es 0.0)
        - Requiere unidad de medida para el cálculo correcto
        - Se calcula como: ibua_valor = ibua_tarifa * cantidad (aproximadamente)
        - Los campos unit_measure_id y per_unit_amount son opcionales pero recomendados

        Validación:
        - Solo se procesa si ibua_valor existe y es mayor a 0
        - Si no aplica, retorna None y no se incluye en la lista de impuestos

        Args:
            item: Instancia de DocumentoItem a procesar

        Returns:
            Optional[Dict[str, Any]]: Diccionario con los datos del impuesto IBUA si aplica,
                                     None si el item no tiene IBUA o el valor es 0.
                                     Estructura:
                                     {
                                         "tax_id": 21,
                                         "tax_amount": float,
                                         "taxable_amount": float,
                                         "percent": 0.0,
                                         "unit_measure_id": int (opcional),
                                         "per_unit_amount": float (opcional)
                                     }

        Fuentes de datos:
        - ibua_valor: DocumentoItem.ibua_valor
        - tot_base: DocumentoItem.tot_base (base imponible)
        - ibua_tarifa: DocumentoItem.ibua_tarifa (tarifa por unidad)
        - unidad_medida: Producto.unidad_medida.dian_unidad.faclatam_id (ID de unidad de medida)
        """
        # Validar que el item tenga IBUA con valor mayor a 0
        if not (item.ibua_valor and item.ibua_valor > Decimal("0")):
            return None

        # Estructura base del impuesto IBUA
        ibua_tax = {
            "tax_id": DocumentoInfo.IBUA_ID_FACLATAM,  # 21
            "tax_amount": float(item.ibua_valor),  # Valor total del IBUA
            "percent": 0.0,  # IBUA no usa porcentaje, siempre 0
            "taxable_amount": float(item.tot_base or Decimal("0")),  # Base imponible
        }

        # unit_measure_id: ID de Faclatam de la unidad de medida del producto
        # Solo se incluye si existe la relación completa: producto -> unidad_medida -> dian_unidad -> faclatam_id
        if (
            item.producto.unidad_medida
            and item.producto.unidad_medida.dian_unidad
            and item.producto.unidad_medida.dian_unidad.faclatam_id
        ):
            ibua_tax["unit_measure_id"] = (
                item.producto.unidad_medida.dian_unidad.faclatam_id
            )

        # per_unit_amount: Tarifa por unidad del IBUA
        # Solo se incluye si existe la tarifa
        if item.ibua_tarifa:
            ibua_tax["per_unit_amount"] = float(item.ibua_tarifa)

        return ibua_tax

    def _procesar_licor_item(
        self, item: "DocumentoItem", tiene_iva_o_inc: bool
    ) -> Optional[Dict[str, Any]]:
        """
        Procesa el impuesto de Licor (Impuesto al Consumo de Licores) de un item.

        El impuesto de Licor es un impuesto especial que se calcula por unidad. Tiene lógica
        especial: si el item tiene IVA o INC, el taxable_amount debe ser 0; si no tiene IVA/INC,
        el taxable_amount es la base del item.

        Campos procesados:
        - tax_id: 19 (ID fijo de Licor en Faclatam según DocumentoInfo.ICL_IMPUESTO_AL_CONSUMO_DE_LICORES_ID_FACLATAM)
        - tax_amount: Valor total del impuesto de Licor (DocumentoItem.licor_valor)
        - taxable_amount: Base imponible (0 si hay IVA/INC, tot_base si no hay IVA/INC)
        - percent: Siempre 0.0 (el impuesto de Licor no usa porcentaje)
        - unit_measure_id: 70 (ID fijo de unidad de medida para licores según DocumentoInfo.UNIDAD_MEDIDA_ID_FACLATAM)
        - per_unit_amount: Valor unitario del impuesto (licor_valor / cantidad, opcional)
        - base_unit_measure: Cantidad de unidades del item (DocumentoItem.cantidad)

        Lógica condicional:
        - Si tiene IVA o INC: taxable_amount = 0.0
        - Si NO tiene IVA ni INC: taxable_amount = tot_base

        Características especiales:
        - Siempre usa unit_measure_id = 70 (unidad estándar para licores)
        - Se calcula por unidad, no por porcentaje
        - Requiere la cantidad del item para calcular per_unit_amount

        Validación:
        - Solo se procesa si licor_valor existe y es mayor a 0
        - Si no aplica, retorna None y no se incluye en la lista de impuestos

        Args:
            item: Instancia de DocumentoItem a procesar
            tiene_iva_o_inc: True si el item tiene IVA o INC, False en caso contrario.
                           Este parámetro determina el cálculo del taxable_amount.

        Returns:
            Optional[Dict[str, Any]]: Diccionario con los datos del impuesto de Licor si aplica,
                                     None si el item no tiene impuesto de Licor o el valor es 0.
                                     Estructura:
                                     {
                                         "tax_id": 19,
                                         "tax_amount": float,
                                         "taxable_amount": float,
                                         "percent": 0.0,
                                         "unit_measure_id": 70,
                                         "per_unit_amount": float (opcional),
                                         "base_unit_measure": float
                                     }

        Fuentes de datos:
        - licor_valor: DocumentoItem.licor_valor
        - tot_base: DocumentoItem.tot_base (solo si no hay IVA/INC)
        - cantidad: DocumentoItem.cantidad (para calcular per_unit_amount y base_unit_measure)
        """
        # Validar que el item tenga impuesto de Licor con valor mayor a 0
        if not (item.licor_valor and item.licor_valor > Decimal("0")):
            return None

        # taxable_amount: base si iva/inc es cero, sino cero
        # Si el item tiene IVA o INC, el taxable_amount del licor debe ser 0
        # Si no tiene IVA ni INC, el taxable_amount es la base del item
        taxable_amount_licor = (
            float(item.tot_base or Decimal("0")) if not tiene_iva_o_inc else 0.0
        )

        # Estructura base del impuesto de Licor
        licor_tax = {
            "tax_id": DocumentoInfo.ICL_IMPUESTO_AL_CONSUMO_DE_LICORES_ID_FACLATAM,  # 19
            "tax_amount": float(item.licor_valor),  # Valor total del impuesto
            "percent": 0.0,  # Licor no usa porcentaje, siempre 0
            "taxable_amount": taxable_amount_licor,  # Base imponible (condicional)
            "unit_measure_id": DocumentoInfo.UNIDAD_MEDIDA_ID_FACLATAM,  # 70 (fijo para licores)
        }

        # per_unit_amount: Valor unitario del impuesto (licor_valor / cantidad)
        # Solo se calcula si hay cantidad válida
        if item.cantidad and item.cantidad > Decimal("0"):
            licor_tax["per_unit_amount"] = float(item.licor_valor / item.cantidad)

        # base_unit_measure: Cantidad de unidades del item
        # Siempre se incluye, representa la cantidad base para el cálculo
        licor_tax["base_unit_measure"] = (
            float(item.cantidad)
            if isinstance(item.cantidad, Decimal)
            else item.cantidad
        )

        return licor_tax

    def _procesar_cigarrillo_item(
        self, item: "DocumentoItem", tiene_iva_o_inc: bool
    ) -> Optional[Dict[str, Any]]:
        """
        Procesa el impuesto de Cigarrillo (Impuesto al Consumo de Cigarrillos) de un item.

        El impuesto de Cigarrillo es un impuesto especial que se calcula por unidad. Similar al
        impuesto de Licor, tiene lógica especial: si el item tiene IVA o INC, tanto el taxable_amount
        como el percent deben ser 0; si no tiene IVA/INC, ambos usan la base del item.

        Campos procesados:
        - tax_id: 19 (ID fijo de Cigarrillo en Faclatam, mismo que Licor según DocumentoInfo.ICL_IMPUESTO_AL_CONSUMO_DE_LICORES_ID_FACLATAM)
        - tax_amount: Valor total del impuesto de Cigarrillo (DocumentoItem.cigarrillo_valor)
        - taxable_amount: Base imponible (0 si hay IVA/INC, tot_base si no hay IVA/INC)
        - percent: Porcentaje (0 si hay IVA/INC, tot_base si no hay IVA/INC)
        - unit_measure_id: 70 (ID fijo de unidad de medida para cigarrillos según DocumentoInfo.UNIDAD_MEDIDA_ID_FACLATAM)
        - per_unit_amount: Valor unitario del impuesto (cigarrillo_valor / cantidad, opcional)
        - base_unit_measure: Cantidad de unidades del item (DocumentoItem.cantidad)

        Lógica condicional:
        - Si tiene IVA o INC:
          * taxable_amount = 0.0
          * percent = 0.0
        - Si NO tiene IVA ni INC:
          * taxable_amount = tot_base
          * percent = tot_base (valor de la base, no porcentaje)

        Nota importante:
        - Aunque el campo se llama "percent", cuando no hay IVA/INC se usa el valor de la base,
          no un porcentaje real. Esto es según la especificación de Faclatam.

        Características especiales:
        - Usa el mismo tax_id que Licor (19)
        - Siempre usa unit_measure_id = 70 (unidad estándar para cigarrillos)
        - Se calcula por unidad, similar al impuesto de Licor
        - Requiere la cantidad del item para calcular per_unit_amount

        Validación:
        - Solo se procesa si cigarrillo_valor existe y es mayor a 0
        - Si no aplica, retorna None y no se incluye en la lista de impuestos

        Args:
            item: Instancia de DocumentoItem a procesar
            tiene_iva_o_inc: True si el item tiene IVA o INC, False en caso contrario.
                           Este parámetro determina el cálculo del taxable_amount y percent.

        Returns:
            Optional[Dict[str, Any]]: Diccionario con los datos del impuesto de Cigarrillo si aplica,
                                     None si el item no tiene impuesto de Cigarrillo o el valor es 0.
                                     Estructura:
                                     {
                                         "tax_id": 19,
                                         "tax_amount": float,
                                         "taxable_amount": float,
                                         "percent": float,
                                         "unit_measure_id": 70,
                                         "per_unit_amount": float (opcional),
                                         "base_unit_measure": float
                                     }

        Fuentes de datos:
        - cigarrillo_valor: DocumentoItem.cigarrillo_valor
        - tot_base: DocumentoItem.tot_base (solo si no hay IVA/INC, para taxable_amount y percent)
        - cantidad: DocumentoItem.cantidad (para calcular per_unit_amount y base_unit_measure)
        """
        # Validar que el item tenga impuesto de Cigarrillo con valor mayor a 0
        if not (item.cigarrillo_valor and item.cigarrillo_valor > Decimal("0")):
            return None

        # taxable_amount: base si iva/inc es cero, sino cero
        # Si el item tiene IVA o INC, el taxable_amount del cigarrillo debe ser 0
        # Si no tiene IVA ni INC, el taxable_amount es la base del item
        taxable_amount_cigarrillo = (
            float(item.tot_base or Decimal("0")) if not tiene_iva_o_inc else 0.0
        )

        # percent: base si iva/inc es cero, sino cero
        # Nota: Aunque se llama "percent", cuando no hay IVA/INC se usa el valor de la base
        # Esto es según la especificación de Faclatam
        percent_cigarrillo = (
            float(item.tot_base or Decimal("0")) if not tiene_iva_o_inc else 0.0
        )

        # Estructura base del impuesto de Cigarrillo
        cigarrillo_tax = {
            "tax_id": DocumentoInfo.ICL_IMPUESTO_AL_CONSUMO_DE_LICORES_ID_FACLATAM,  # 19 (mismo que Licor)
            "tax_amount": float(item.cigarrillo_valor),  # Valor total del impuesto
            "percent": percent_cigarrillo,  # Valor condicional (base si no hay IVA/INC, 0 si hay)
            "taxable_amount": taxable_amount_cigarrillo,  # Base imponible (condicional)
            "unit_measure_id": DocumentoInfo.UNIDAD_MEDIDA_ID_FACLATAM,  # 70 (fijo para cigarrillos)
        }

        # per_unit_amount: Valor unitario del impuesto (cigarrillo_valor / cantidad)
        # Solo se calcula si hay cantidad válida
        if item.cantidad and item.cantidad > Decimal("0"):
            cigarrillo_tax["per_unit_amount"] = float(
                item.cigarrillo_valor / item.cantidad
            )

        # base_unit_measure: Cantidad de unidades del item
        # Siempre se incluye, representa la cantidad base para el cálculo
        cigarrillo_tax["base_unit_measure"] = (
            float(item.cantidad)
            if isinstance(item.cantidad, Decimal)
            else item.cantidad
        )

        return cigarrillo_tax

    def _resolver_unidad_medida_item(self, item: "DocumentoItem") -> int:
        """Obtiene la unidad de medida Faclatam del producto.

        Si el producto no tiene unidad DIAN válida, asigna la unidad general configurada
        con dian_unidad_id=70 en inp_unidad_medida.
        """
        unidad_medida = item.producto.unidad_medida
        if (
            unidad_medida
            and unidad_medida.dian_unidad
            and unidad_medida.dian_unidad.faclatam_id
        ):
            return unidad_medida.dian_unidad.faclatam_id

        db_alias = self._get_db()
        unidad_general = (
            UnidadDeMedida.objects.using(db_alias)
            .select_related("dian_unidad")
            .filter(dian_unidad_id=DocumentoInfo.UNIDAD_MEDIDA_ID_FACLATAM)
            .first()
        )
        if unidad_general:
            item.producto.unidad_medida = unidad_general
            item.producto.save(using=db_alias, update_fields=["unidad_medida"])
            if unidad_general.dian_unidad and unidad_general.dian_unidad.faclatam_id:
                return unidad_general.dian_unidad.faclatam_id

        return DocumentoInfo.UNIDAD_MEDIDA_ID_FACLATAM

    @staticmethod
    def _es_item_gratis(item: "DocumentoItem") -> bool:
        """
        DIAN FAW01: línea con LineExtensionAmount en cero se trata como obsequio.
        """
        tot_base = item.tot_base if item.tot_base is not None else Decimal("0")
        return tot_base == Decimal("0")

    def _resolver_precio_comercial_item(self, item: "DocumentoItem") -> Decimal:
        """Precio de catálogo para cac:PricingReference en ítems gratis.

        Preferencia: precio activo numero_precio=1; si no, el menor numero_precio
        activo con valor > 0.
        """
        precios = [
            p
            for p in item.producto.producto_precio.all()
            if p.activo and p.precio is not None and p.precio > Decimal("0")
        ]
        if not precios:
            precios = list(
                ProductoPrecio.objects.using(self._get_db())
                .filter(
                    producto_id=item.producto_id,
                    activo=True,
                    precio__gt=0,
                )
                .order_by("numero_precio")
            )
        else:
            precios.sort(key=lambda p: p.numero_precio)

        if not precios:
            codigo = item.producto.codigo or item.producto_id
            descripcion = item.producto.descripcion or ""
            raise ValueError(
                f"El ítem gratis '{descripcion}' (código {codigo}) no tiene precio "
                "comercial en catálogo. Configure un precio activo mayor a cero para "
                "enviarlo a la DIAN (regla FAW01 / PricingReference)."
            )

        for precio in precios:
            if precio.numero_precio == 1:
                return precio.precio
        return precios[0].precio

    @staticmethod
    def _cantidad_a_float(valor):
        if isinstance(valor, Decimal):
            return float(valor)
        return valor

    def _linea_detalle_item(self, item) -> Dict[str, Any]:
        es_gratis = self._es_item_gratis(item)
        invoice_lines = {
            "unit_measure_id": self._resolver_unidad_medida_item(item),
            "invoiced_quantity": self._cantidad_a_float(item.cantidad),
            "line_extension_amount": float(item.tot_base or Decimal("0")),
            "free_of_charge_indicator": es_gratis,
        }
        if es_gratis:
            invoice_lines["reference_price_id"] = (
                DocumentoInfo.PRECIO_REF_VALOR_COMERCIAL_ID_FACLATAM
            )
        if item.observaciones:
            invoice_lines["notes"] = item.observaciones[:500]
        descuentos = self._cargar_detalle_descuentos(item)
        if descuentos:
            invoice_lines["allowance_charges"] = descuentos
        impuestos = self._cargar_impuestos_items(item)
        if impuestos:
            invoice_lines["tax_totals"] = impuestos
        invoice_lines["description"] = item.producto.descripcion or ""
        invoice_lines["code"] = item.producto.codigo or ""
        invoice_lines["type_item_identification_id"] = (
            DocumentoInfo.ID_ESTANDAR_DE_ADOPCION_DEL_CONTRIBUYENTE
        )
        if es_gratis:
            invoice_lines["price_amount"] = float(
                self._resolver_precio_comercial_item(item)
            )
        else:
            invoice_lines["price_amount"] = float(item.precio_unitario or Decimal("0"))
        invoice_lines["base_quantity"] = self._cantidad_a_float(item.cantidad)
        if self._es_documento_soporte():
            invoice_lines["type_generation_transmition_id"] = 1
            invoice_lines["start_date"] = self.documento.fecha.strftime("%Y-%m-%d")
        return invoice_lines

    def _cargar_lineas_de_detalle(self) -> List[Dict[str, Any]]:
        """
        Carga y estructura todas las líneas de detalle (items) del documento para enviar a Faclatam.

        Este método procesa cada item del documento y genera la estructura completa de la línea de detalle
        según la especificación de Faclatam, incluyendo información del producto, cantidades, precios,
        descuentos, impuestos y campos especiales según el tipo de documento.

        Proceso:
        1. Ajusta valores de impuestos si es necesario (para evitar diferencias de redondeo)
        2. Itera sobre todos los items del documento
        3. Para cada item, carga todos los campos requeridos y opcionales
        4. Aplica lógica condicional según el tipo de documento (soporte, producto gratis, etc.)

        Campos obligatorios por item:
        - unit_measure_id: ID de Faclatam de la unidad de medida del producto
        - invoiced_quantity: Cantidad facturada del item
        - line_extension_amount: Valor base del item (sin impuestos)
        - description: Descripción del producto
        - code: Código del producto
        - type_item_identification_id: ID del estándar de identificación (siempre 4)
        - price_amount: Precio unitario de venta (valor comercial si es gratis)
        - base_quantity: Cantidad base para cálculos

        Campos opcionales por item:
        - free_of_charge_indicator: True si tot_base == 0 (obsequio DIAN FAW01)
        - notes: Observaciones del item (máximo 500 caracteres)
        - allowance_charges: Descuentos aplicados al item
        - tax_totals: Impuestos aplicados al item (IVA, INC, ICUI, IBUA, Licor, Cigarrillo)
        - type_generation_transmition_id: Solo para documentos de soporte (valor 1)
        - start_date: Fecha de inicio, solo para documentos de soporte
        - reference_price_id: Obligatorio si free_of_charge_indicator (valor comercial = 1)

        Returns:
            List[Dict[str, Any]]: Lista de diccionarios, cada uno representa una línea de detalle
                                 con todos los campos estructurados según la especificación de Faclatam

        Raises:
            ValueError: Si un ítem gratis no tiene precio comercial en catálogo

        Notas:
        - Todos los valores Decimal se convierten a float para serialización JSON
        - Los campos opcionales solo se incluyen si tienen valor
        - Los descuentos e impuestos se cargan mediante métodos auxiliares especializados
        """
        self._ajustar_valor_impuesto_item()
        return [
            self._linea_detalle_item(item)
            for item in self._items_para_facturacion_electronica()
        ]

    def _get_total_por_impuesto_tarifa_de_items(self) -> Dict[str, Dict[str, Any]]:
        """Obtiene los totales de impuestos agrupados por tarifa/porcentaje desde los
        items.

        Returns:
            Dict con estructura: {
                "iva_{porcentaje}": {"tax_id": 1, "tax_amount": ..., "percent": ..., "taxable_amount": ...},
                "inc_{porcentaje}": {"tax_id": 4, "tax_amount": ..., "percent": ..., "taxable_amount": ...},
                "icui_{tarifa}": {"tax_id": 22, "tax_amount": ..., "percent": ..., "taxable_amount": ...},
            }
        """
        impuestos_agrupados = {}

        for item in self._items_para_facturacion_electronica():
            self._agrupar_iva_por_item(item, impuestos_agrupados)
            self._agrupar_inc_por_item(item, impuestos_agrupados)
            self._agrupar_icui_por_item(item, impuestos_agrupados)

        return impuestos_agrupados

    def _agrupar_iva_por_item(
        self, item: "DocumentoItem", impuestos_agrupados: Dict[str, Dict[str, Any]]
    ) -> None:
        """Agrupa el IVA de un item en el diccionario de impuestos agrupados.

        Args:
            item: Instancia de DocumentoItem
            impuestos_agrupados: Diccionario donde se acumulan los impuestos agrupados
        """
        if not (item.tot_valor_iva and item.tot_valor_iva > Decimal("0")):
            return

        porcentaje = (
            float(item.impuesto_iva_porcentaje) if item.impuesto_iva_porcentaje else 0.0
        )
        key = f"iva_{porcentaje}"

        if key not in impuestos_agrupados:
            impuestos_agrupados[key] = {
                "tax_id": 1,
                "tax_amount": Decimal("0"),
                "percent": porcentaje,
                "taxable_amount": Decimal("0"),
            }

        impuestos_agrupados[key]["tax_amount"] += item.tot_valor_iva
        impuestos_agrupados[key]["taxable_amount"] += item.tot_base or Decimal("0")

    def _agrupar_inc_por_item(
        self, item: "DocumentoItem", impuestos_agrupados: Dict[str, Dict[str, Any]]
    ) -> None:
        """Agrupa el INC (ICO) de un item en el diccionario de impuestos agrupados.

        Args:
            item: Instancia de DocumentoItem
            impuestos_agrupados: Diccionario donde se acumulan los impuestos agrupados
        """
        if not (item.tot_valor_inc and item.tot_valor_inc > Decimal("0")):
            return

        porcentaje = (
            float(item.impuesto_inc_porcentaje) if item.impuesto_inc_porcentaje else 0.0
        )
        key = f"inc_{porcentaje}"

        if key not in impuestos_agrupados:
            impuestos_agrupados[key] = {
                "tax_id": 4,
                "tax_amount": Decimal("0"),
                "percent": porcentaje,
                "taxable_amount": Decimal("0"),
            }

        impuestos_agrupados[key]["tax_amount"] += item.tot_valor_inc
        impuestos_agrupados[key]["taxable_amount"] += item.tot_base_inc or Decimal("0")

    def _agrupar_icui_por_item(
        self, item: "DocumentoItem", impuestos_agrupados: Dict[str, Dict[str, Any]]
    ) -> None:
        """Agrupa el ICUI de un item en el diccionario de impuestos agrupados.

        Args:
            item: Instancia de DocumentoItem
            impuestos_agrupados: Diccionario donde se acumulan los impuestos agrupados
        """
        if not (item.icui_valor and item.icui_valor > Decimal("0")):
            return

        tarifa = float(item.icui_tarifa) if item.icui_tarifa else 0.0
        key = f"icui_{tarifa}"

        if key not in impuestos_agrupados:
            impuestos_agrupados[key] = {
                "tax_id": DocumentoInfo.ICUI_ID_FACLATAM,  # 22
                "tax_amount": Decimal("0"),
                "percent": tarifa,
                "taxable_amount": Decimal("0"),
            }

        impuestos_agrupados[key]["tax_amount"] += item.icui_valor
        impuestos_agrupados[key]["taxable_amount"] += item.tot_base or Decimal("0")

    def _cargar_impuestos_totales(
        self,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Carga los totales de impuestos del documento.

        Notas:
        - Es un total por impuesto tarifa, ejemplo, IVA del 19, IVA del 5 (excepto IBUA)
        - No incluye bolsas
        - Sacar del detalle de los impuestos de items usando _get_total_por_impuesto_tarifa_de_items
        - Si no hay impuestos de cabecera, no se reporta el grupo tax_totals

        * IBUA: Se totaliza por per_unit_amount (tarifa)
        * Licores: Se totaliza por Tarifa, valor unidad, contenido
        * Otros: Se totaliza por tipo impuesto y porcentaje

        Returns:
            Tupla con (tax_totals, with_holding_tax_total)
            - tax_totals: Lista de impuestos agrupados (puede estar vacía)
            - with_holding_tax_total: Retenciones RF (tax_id 5) e ICA (tax_id 6)
        """
        impuestos = []
        retenciones = self._totalizar_retenciones()

        # Impuestos estándar (IVA, INC, ICUI) - Se agrupan por tarifa/porcentaje
        impuestos.extend(self._totalizar_impuestos_estandar())

        # IBUA - Se totaliza por per_unit_amount (tarifa)
        if self.documento.tot_valor_ibua and self.documento.tot_valor_ibua > Decimal(
            "0"
        ):
            impuestos.extend(self._totalizar_ibua())

        # Licores - Se totaliza por Tarifa
        if self.documento.tot_valor_licor and self.documento.tot_valor_licor > Decimal(
            "0"
        ):
            impuestos.extend(self._totalizar_licor())

        # Cigarrillo - Se totaliza por Tarifa
        if (
            self.documento.tot_valor_cigarrillo
            and self.documento.tot_valor_cigarrillo > Decimal("0")
        ):
            impuestos.extend(self._totalizar_cigarrillo())

        return impuestos, retenciones

    def _totalizar_retenciones(self) -> List[Dict[str, Any]]:
        """
        Arma with_holding_tax_total desde totales de cabecera.
        FactLatam: tax_id 5 = ReteFuente, tax_id 6 = ReteICA.
        """
        doc = self.documento
        base = Decimal(str(doc.tot_gran_total or 0)) - Decimal(
            str(doc.tot_valor_iva or 0)
        )
        if base < 0:
            base = Decimal("0")
        out: List[Dict[str, Any]] = []

        rf = Decimal(str(doc.tot_valor_retefuente or 0))
        if rf > 0:
            percent = Decimal("0")
            if base > 0:
                percent = (rf * Decimal("100") / base).quantize(Decimal("0.01"))
            out.append(
                {
                    "tax_id": 5,
                    "tax_amount": float(rf),
                    "percent": float(percent),
                    "taxable_amount": float(base),
                }
            )

        ri = Decimal(str(doc.tot_valor_reteica or 0))
        if ri > 0:
            percent = Decimal("0")
            if base > 0:
                percent = (ri * Decimal("100") / base).quantize(Decimal("0.01"))
            out.append(
                {
                    "tax_id": 6,
                    "tax_amount": float(ri),
                    "percent": float(percent),
                    "taxable_amount": float(base),
                }
            )
        return out

    def _totalizar_impuestos_estandar(self) -> List[Dict[str, Any]]:
        """Totaliza los impuestos estándar (IVA, INC, ICUI) agrupados por
        tarifa/porcentaje.

        Returns:
            Lista de impuestos estándar agrupados
        """
        impuestos = []

        # Obtener impuestos agrupados por tarifa/porcentaje (IVA, INC, ICUI)
        impuestos_agrupados = self._get_total_por_impuesto_tarifa_de_items()

        # Convertir los impuestos agrupados a lista
        for impuesto_data in impuestos_agrupados.values():
            impuestos.append(
                {
                    "tax_id": impuesto_data["tax_id"],
                    "tax_amount": float(impuesto_data["tax_amount"]),
                    "percent": impuesto_data["percent"],
                    "taxable_amount": float(impuesto_data["taxable_amount"]),
                }
            )

        return impuestos

    def _acumular_ibua_item(self, item, grupos) -> None:
        if not item.ibua_valor or item.ibua_valor <= Decimal("0"):
            return
        per_unit = float(item.ibua_tarifa) if item.ibua_tarifa else 0.0
        if per_unit not in grupos:
            grupos[per_unit] = {
                "tax_id": DocumentoInfo.IBUA_ID_FACLATAM,
                "tax_amount": Decimal("0"),
                "percent": 0.0,
                "taxable_amount": Decimal("0"),
                "unit_measure_id": None,
                "per_unit_amount": per_unit,
                "base_unit_measure": None,
            }
            self._asignar_unidad_ibua(item, grupos[per_unit])
        grupos[per_unit]["tax_amount"] += item.ibua_valor
        grupos[per_unit]["taxable_amount"] += item.tot_base or Decimal("0")

    @staticmethod
    def _asignar_unidad_ibua(item, grupo) -> None:
        unidad = item.producto.unidad_medida
        if unidad and unidad.dian_unidad:
            grupo["unit_measure_id"] = unidad.dian_unidad.faclatam_id

    @staticmethod
    def _impuesto_ibua_desde_grupo(ibua_data) -> Dict[str, Any]:
        impuesto = {
            "tax_id": ibua_data["tax_id"],
            "tax_amount": float(ibua_data["tax_amount"]),
            "percent": ibua_data["percent"],
            "taxable_amount": float(ibua_data["taxable_amount"]),
        }
        if ibua_data["unit_measure_id"]:
            impuesto["unit_measure_id"] = ibua_data["unit_measure_id"]
        if ibua_data["per_unit_amount"]:
            impuesto["per_unit_amount"] = ibua_data["per_unit_amount"]
        if ibua_data["base_unit_measure"] is not None:
            impuesto["base_unit_measure"] = ibua_data["base_unit_measure"]
        return impuesto

    def _totalizar_ibua(self) -> List[Dict[str, Any]]:
        """
        Totaliza los impuestos IBUA agrupados por per_unit_amount.
        """
        grupos = {}
        for item in self._items_para_facturacion_electronica():
            self._acumular_ibua_item(item, grupos)
        return [self._impuesto_ibua_desde_grupo(data) for data in grupos.values()]

    def _documento_tiene_iva_o_inc(self) -> bool:
        iva = (self.documento.tot_valor_iva or Decimal("0")) > Decimal("0")
        inc = (self.documento.tot_valor_inc or Decimal("0")) > Decimal("0")
        return iva or inc

    def _agrupar_impuesto_especial(self, grupos, item, *, valor, tarifa, prefijo):
        if not valor or valor <= Decimal("0"):
            return
        tarifa_f = float(tarifa) if tarifa else 0.0
        key = f"{prefijo}_{tarifa_f}"
        if key not in grupos:
            tax_id = DocumentoInfo.ICL_IMPUESTO_AL_CONSUMO_DE_LICORES_ID_FACLATAM
            grupos[key] = {
                "tax_id": tax_id,
                "tax_amount": Decimal("0"),
                "percent": 0.0,
                "taxable_amount": Decimal("0"),
                "unit_measure_id": DocumentoInfo.UNIDAD_MEDIDA_ID_FACLATAM,
                "per_unit_amount": 0.0,
                "base_unit_measure": Decimal("0"),
            }
        grupos[key]["tax_amount"] += valor
        grupos[key]["taxable_amount"] += item.tot_base or Decimal("0")
        grupos[key]["base_unit_measure"] += item.cantidad or Decimal("0")

    @staticmethod
    def _per_unit_impuesto_especial(data) -> float:
        base = data["base_unit_measure"]
        if base > Decimal("0"):
            return float(data["tax_amount"] / base)
        return float(data["tax_amount"])

    @staticmethod
    def _monto_si_sin_iva_inc(valor, tiene_iva_o_inc) -> float:
        if tiene_iva_o_inc:
            return 0.0
        return float(valor)

    def _totalizar_licor(self) -> List[Dict[str, Any]]:
        """
        Totaliza los impuestos de Licor agrupados por tarifa.
        """
        grupos = {}
        tiene_iva_o_inc = self._documento_tiene_iva_o_inc()
        for item in self._items_para_facturacion_electronica():
            self._agrupar_impuesto_especial(
                grupos,
                item,
                valor=item.licor_valor,
                tarifa=item.licor_tarifa,
                prefijo="licor",
            )
        impuestos = []
        for data in grupos.values():
            impuestos.append(
                {
                    "tax_id": data["tax_id"],
                    "tax_amount": float(data["tax_amount"]),
                    "percent": 0.0,
                    "taxable_amount": self._monto_si_sin_iva_inc(
                        data["taxable_amount"], tiene_iva_o_inc
                    ),
                    "unit_measure_id": data["unit_measure_id"],
                    "per_unit_amount": self._per_unit_impuesto_especial(data),
                    "base_unit_measure": float(data["base_unit_measure"]),
                }
            )
        return impuestos

    def _totalizar_cigarrillo(self) -> List[Dict[str, Any]]:
        """
        Totaliza los impuestos de Cigarrillo agrupados por tarifa.
        """
        grupos = {}
        tiene_iva_o_inc = self._documento_tiene_iva_o_inc()
        for item in self._items_para_facturacion_electronica():
            self._agrupar_impuesto_especial(
                grupos,
                item,
                valor=item.cigarrillo_valor,
                tarifa=item.cigarrillo_tarifa,
                prefijo="cigarrillo",
            )
        impuestos = []
        for data in grupos.values():
            base = self._monto_si_sin_iva_inc(data["taxable_amount"], tiene_iva_o_inc)
            impuestos.append(
                {
                    "tax_id": data["tax_id"],
                    "tax_amount": float(data["tax_amount"]),
                    "percent": base,
                    "taxable_amount": base,
                    "unit_measure_id": data["unit_measure_id"],
                    "per_unit_amount": self._per_unit_impuesto_especial(data),
                    "base_unit_measure": float(data["base_unit_measure"]),
                }
            )
        return impuestos

    def _obtener_resolucion(self) -> Optional[Resolucion]:
        """
        Resolución vigente del documento actual (factura u otro tipo con resolución).
        """
        return self._obtener_resolucion_para_documento(self.documento)

    def _obtener_prefijos_base_nota_faclatam(self) -> tuple[str, str]:
        """
        prefijo_facturacion y prefijo_bodega para armar prefix NC/ND como en
        ResolucionesService._validated_para_resolucion_nota.
        """
        db = self._get_db()
        prefijo_doc = (self.documento.prefijo or "").strip()
        bodega = (
            Bodega.objects.using(db)
            .filter(prefijo=prefijo_doc, activo=True)
            .only("prefijo")
            .first()
        )
        prefijo_bodega = ((bodega.prefijo if bodega else prefijo_doc) or "").strip()

        prefijo_facturacion = ""
        factura_origen = self.documento.factura_origen
        if factura_origen:
            resolucion_fv = self._obtener_resolucion_para_documento(factura_origen)
            if resolucion_fv:
                prefijo_facturacion = (resolucion_fv.prefijo_facturacion or "").strip()

        if not prefijo_facturacion:
            resolucion_nc_nd = self._obtener_resolucion_para_documento(self.documento)
            if resolucion_nc_nd:
                prefijo_facturacion = (
                    resolucion_nc_nd.prefijo_facturacion or ""
                ).strip()

        return prefijo_facturacion, prefijo_bodega

    def _obtener_resolucion_para_documento(
        self, documento: Documento
    ) -> Optional[Resolucion]:
        """Obtiene la resolución asociada a un documento.

        Busca primero en DocumentoResoluciones, si no existe, busca por tipo y bodega.
        """
        db = self._get_db()
        documento_resolucion = (
            documento.documentos_resoluciones.using(db)
            .select_related("resolucion")
            .first()
        )
        if documento_resolucion:
            resolucion = documento_resolucion.resolucion
            if resolucion.esta_vigente(documento.fecha):
                return resolucion

        try:
            bodega = Bodega.objects.using(db).get(
                prefijo=documento.prefijo, activo=True
            )
        except Bodega.DoesNotExist:
            return None

        resoluciones = (
            Resolucion.objects.using(db)
            .filter(
                tipo_documento=documento.tipo_de_documento,
                bodega=bodega,
                factura_inicial__lte=documento.numero_documento,
                factura_final__gte=documento.numero_documento,
                fecha_expedicion__lte=documento.fecha,
            )
            .select_related("tipo_documento", "bodega")
        )

        for resolucion in resoluciones:
            if resolucion.esta_vigente(documento.fecha):
                return resolucion

        return None

    # ========================================================================
    # SISTEMA DE HANDLERS DINÁMICOS POR REGLA
    # ========================================================================
    # Los handlers se almacenan en _handlers_por_regla (atributo de clase)
    # Cada handler recibe: (error_procesado, xml_decodificado, resultado)
    # y puede modificar error_procesado o resultado con información adicional

    @staticmethod
    def registrar_handler_regla(codigo_regla: str, handler: callable) -> None:
        """
        Registra un handler para procesar una regla específica.

        Los handlers se ejecutan cuando se detecta un error con el código de regla especificado.
        Cada handler recibe:
        - error_procesado: Dict con la información del error ya parseada
        - xml_decodificado: String con el XML decodificado (o None si no se pudo decodificar)
        - resultado: Dict con el resultado completo del procesamiento (puede modificarse)

        Args:
            codigo_regla: Código de la regla (ej: "90", "FAD09e")
            handler: Función que procesa la regla específica
                    Signature: handler(error_procesado: Dict, xml_decodificado: Optional[str], resultado: Dict) -> None

        Ejemplo:
            def mi_handler(error, xml, resultado):
                # Procesar regla específica
                error["fecha_recibido"] = extraer_fecha_desde_xml(xml)

            DocumentoElectronicoService.registrar_handler_regla("90", mi_handler)
        """
        DocumentoElectronicoService._handlers_por_regla[codigo_regla] = handler

    @staticmethod
    @staticmethod
    def _namespaces_ubl() -> Dict[str, str]:
        return {
            "cac": (
                "urn:oasis:names:specification:ubl:schema:xsd:"
                "CommonAggregateComponents-2"
            ),
            "cbc": (
                "urn:oasis:names:specification:ubl:schema:xsd:"
                "CommonBasicComponents-2"
            ),
            "xades": "http://uri.etsi.org/01903/v1.3.2#",
            "xades141": "http://uri.etsi.org/01903/v1.4.1#",
        }

    @staticmethod
    def _buscar_signing_time(root, namespaces):
        rutas = (
            (".//xades:SigningTime", namespaces),
            (".//xades141:SigningTime", namespaces),
            (".//{http://uri.etsi.org/01903/v1.3.2#}SigningTime", None),
            (".//{http://uri.etsi.org/01903/v1.4.1#}SigningTime", None),
            (".//SigningTime", None),
        )
        for ruta, ns in rutas:
            nodo = root.find(ruta, ns) if ns else root.find(ruta)
            if nodo is not None and nodo.text:
                return nodo.text
        return None

    @staticmethod
    def _buscar_fecha_en_document_response(root, namespaces):
        document_response = root.find(".//cac:DocumentResponse", namespaces)
        if document_response is None:
            document_response = root.find(".//DocumentResponse")
        if document_response is None:
            return None
        response_date = document_response.find("cbc:ResponseDate", namespaces)
        if response_date is None:
            response_date = document_response.find("ResponseDate")
        if response_date is not None and response_date.text:
            return response_date.text
        response_time = document_response.find("cbc:ResponseTime", namespaces)
        if response_time is None:
            response_time = document_response.find("ResponseTime")
        if response_time is not None and response_time.text:
            return response_time.text
        return None

    @staticmethod
    def _buscar_response_date_root(root, namespaces):
        response_date = root.find(".//cbc:ResponseDate", namespaces)
        if response_date is None:
            response_date = root.find(".//ResponseDate")
        if response_date is not None:
            return response_date.text
        return None

    @staticmethod
    def _partir_fecha_hora_regla_90(fecha_hora_recibido):
        if not fecha_hora_recibido:
            return None, None
        formatos_iso = (
            "%Y-%m-%dT%H:%M:%S%z",
            "%Y-%m-%dT%H:%M:%S.%f%z",
            "%Y-%m-%dT%H:%M:%SZ",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d %H:%M:%S",
        )
        dt = None
        try:
            for formato in formatos_iso:
                try:
                    dt = datetime.strptime(fecha_hora_recibido, formato)
                    break
                except ValueError:
                    continue
            if dt is None:
                dt = datetime.fromisoformat(fecha_hora_recibido.replace("Z", "+00:00"))
        except Exception:
            return None, None
        if not dt:
            return None, None
        return dt.strftime("%Y-%m-%d"), dt.strftime("%H:%M:%S")

    @staticmethod
    def _marcar_regla_90_vacia(error_procesado, nota) -> None:
        error_procesado["fecha_hora_recibido_dian"] = None
        error_procesado["fecha_recibido_dian"] = None
        error_procesado["hora_recibido_dian"] = None
        error_procesado["nota_regla_90"] = nota

    @staticmethod
    def _guardar_campos_regla_90(error_procesado, fecha_hora, fecha, hora) -> None:
        error_procesado["fecha_hora_recibido_dian"] = fecha_hora
        error_procesado["fecha_recibido_dian"] = fecha
        error_procesado["hora_recibido_dian"] = hora
        if not fecha_hora:
            error_procesado["nota_regla_90"] = (
                "No se encontró fecha/hora de recibido en el XML"
            )
            return
        if fecha and hora:
            error_procesado["nota_regla_90"] = (
                f"Fecha recibido DIAN: {fecha}, Hora: {hora}"
            )
            return
        error_procesado["nota_regla_90"] = (
            f"Fecha/hora recibido DIAN: {fecha_hora} (formato no parseado)"
        )

    def _procesar_regla_90(
        error_procesado: Dict[str, Any],
        xml_decodificado: Optional[str],
        resultado: Dict[str, Any],
    ) -> None:
        """Handler específico para la regla 90.

        Extrae la fecha y hora de recibido de la DIAN desde el XML decodificado.

        Args:
            error_procesado: Dict con la información del error (se modifica in-place)
            xml_decodificado: String con el XML decodificado
            resultado: Dict con el resultado completo (se puede modificar)
        """
        if not xml_decodificado:
            DocumentoElectronicoService._marcar_regla_90_vacia(
                error_procesado,
                "No se pudo decodificar el XML para extraer fecha/hora",
            )
            return

        try:
            root = ET.fromstring(xml_decodificado)
            namespaces = DocumentoElectronicoService._namespaces_ubl()
            fecha_hora = (
                DocumentoElectronicoService._buscar_signing_time(root, namespaces)
                or DocumentoElectronicoService._buscar_fecha_en_document_response(
                    root, namespaces
                )
                or DocumentoElectronicoService._buscar_response_date_root(
                    root, namespaces
                )
            )
            fecha, hora = DocumentoElectronicoService._partir_fecha_hora_regla_90(
                fecha_hora
            )
            DocumentoElectronicoService._guardar_campos_regla_90(
                error_procesado, fecha_hora, fecha, hora
            )
        except Exception as exc:
            DocumentoElectronicoService._marcar_regla_90_vacia(
                error_procesado,
                f"Error al extraer fecha/hora del XML: {exc}",
            )

    @staticmethod
    def _ejecutar_handlers_regla(
        error_procesado: Dict[str, Any],
        xml_decodificado: Optional[str],
        resultado: Dict[str, Any],
    ) -> None:
        """Ejecuta los handlers registrados para el código de regla del error.

        Si hay un handler registrado para el código de regla del error, lo ejecuta.
        Los handlers pueden modificar error_procesado o resultado para agregar información adicional.

        Args:
            error_procesado: Dict con la información del error (puede ser modificado por el handler)
            xml_decodificado: String con el XML decodificado (o None)
            resultado: Dict con el resultado completo (puede ser modificado por el handler)
        """
        codigo_regla = error_procesado.get("codigo_regla")
        if not codigo_regla:
            return

        handler = DocumentoElectronicoService._handlers_por_regla.get(codigo_regla)
        if handler:
            try:
                handler(error_procesado, xml_decodificado, resultado)
            except Exception as e:
                # Si el handler falla, registrar el error pero no fallar el procesamiento
                error_procesado[f"error_handler_{codigo_regla}"] = (
                    f"Error al ejecutar handler: {str(e)}"
                )

    @staticmethod
    def _obtener_valor_por_ruta(data: Dict[str, Any], ruta: str) -> Any:
        """
        Obtiene un valor de un diccionario anidado usando una ruta en formato string.

        La ruta debe estar en formato "clave1.clave2.clave3" y se navega por el diccionario
        anidado para obtener el valor final.

        Args:
            data: Diccionario anidado del cual extraer el valor
            ruta: Ruta en formato string separada por puntos (ej: "ResponseDian.Envelope.Body")

        Returns:
            Valor encontrado en la ruta, o None si la ruta no existe o está vacía

        Ejemplo:
            data = {"a": {"b": {"c": "valor"}}}
            _obtener_valor_por_ruta(data, "a.b.c")  # Retorna "valor"
        """
        if not ruta:
            return None

        partes = ruta.split(".")
        valor_actual = data

        for parte in partes:
            if not isinstance(valor_actual, dict):
                return None
            valor_actual = valor_actual.get(parte)
            if valor_actual is None:
                return None

        return valor_actual

    @staticmethod
    def _parsear_fecha_hora_dian(raw: str) -> Optional[datetime]:
        if not raw:
            return None
        if raw.endswith("Z"):
            raw = f"{raw[:-1]}+00:00"
        try:
            return datetime.fromisoformat(raw)
        except ValueError:
            for formato in DocumentoElectronicoService._FORMATOS_FECHA_DIAN:
                try:
                    return datetime.strptime(raw, formato)
                except ValueError:
                    continue
        return None

    @staticmethod
    def _a_hora_bogota(dt: datetime) -> datetime:
        from zoneinfo import ZoneInfo

        from django.utils import timezone as django_tz

        bogota = ZoneInfo("America/Bogota")
        if django_tz.is_naive(dt):
            return django_tz.make_aware(dt, bogota)
        return dt.astimezone(bogota)

    @staticmethod
    def _normalizar_fecha_hora_dian(valor: Any) -> Optional[datetime]:
        """
        Parsea fecha/hora DIAN (SigningTime, etc.) y la devuelve en America/Bogota.
        """
        if valor is None:
            return None
        if isinstance(valor, datetime):
            dt = valor
        else:
            dt = DocumentoElectronicoService._parsear_fecha_hora_dian(
                str(valor).strip()
            )
            if dt is None:
                return None
        return DocumentoElectronicoService._a_hora_bogota(dt)

    @staticmethod
    def _resultado_inicial_procesar_respuesta_dian(
        respuesta_dian: Dict[str, Any],
    ) -> Dict[str, Any]:
        return {
            "success": respuesta_dian.get("success", False),
            "is_valid": False,
            "status_code": None,
            "status_description": None,
            "status_message": None,
            "cufe": DocumentoElectronicoService._extraer_cufe_o_cude_respuesta_faclatam(
                respuesta_dian
            ),
            "qr_str": DocumentoElectronicoService._extraer_qr_str_de_respuesta_faclatam(
                respuesta_dian
            ),
            "xml_document_key": None,
            "xml_file_name": None,
            "prefijo_numero_documento": None,
            "prefijo": None,
            "numero_documento": None,
            "response_resultado": None,
            "response_mensaje": None,
            "response_object": respuesta_dian,
            "errores_generales": [],
            "errores_por_linea": [],
            "certificate_days_left": respuesta_dian.get("certificate_days_left"),
            "resolution_days_left": respuesta_dian.get("resolution_days_left"),
            "send_email_success": respuesta_dian.get("send_email_success", False),
            "urlinvoicexml": respuesta_dian.get("urlinvoicexml"),
            "urlinvoicepdf": respuesta_dian.get("urlinvoicepdf"),
            "urlinvoiceattached": respuesta_dian.get("urlinvoiceattached"),
            "zipkey": None,
            "fecha_hora_aceptacion": None,
        }

    @staticmethod
    def _rellenar_estado_respuesta_dian_desde_rutas(
        resultado: Dict[str, Any],
        respuesta_dian: Dict[str, Any],
        rutas: Dict[str, Any],
    ) -> None:
        obtener = DocumentoElectronicoService._obtener_valor_por_ruta
        is_valid_str = obtener(respuesta_dian, rutas.get("is_valid"))
        resultado["is_valid"] = (
            str(is_valid_str).lower() == "true" if is_valid_str else False
        )
        resultado["status_code"] = obtener(respuesta_dian, rutas.get("status_code"))
        resultado["status_description"] = obtener(
            respuesta_dian, rutas.get("status_description")
        )
        resultado["status_message"] = obtener(
            respuesta_dian, rutas.get("status_message")
        )
        resultado["xml_document_key"] = obtener(
            respuesta_dian, rutas.get("xml_document_key")
        )
        resultado["xml_file_name"] = obtener(respuesta_dian, rutas.get("xml_file_name"))
        resultado["zipkey"] = obtener(respuesta_dian, rutas.get("zipkey"))

    @staticmethod
    def _parsear_mensaje_error_general_dian(error_str: str) -> Dict[str, Any]:
        error_procesado: Dict[str, Any] = {
            "mensaje": error_str,
            "codigo_regla": None,
            "tipo": None,
            "descripcion": error_str,
        }
        if "Regla:" not in error_str:
            return error_procesado
        partes = error_str.split(",", 1)
        if partes:
            regla_part = partes[0].strip()
            if "Regla:" in regla_part:
                error_procesado["codigo_regla"] = regla_part.split("Regla:")[1].strip()
        if len(partes) >= 2:
            tipo_desc = partes[1].strip()
            if ":" in tipo_desc:
                tipo_parts = tipo_desc.split(":", 1)
                error_procesado["tipo"] = tipo_parts[0].strip()
                error_procesado["descripcion"] = (
                    tipo_parts[1].strip() if len(tipo_parts) > 1 else tipo_desc
                )
            else:
                error_procesado["descripcion"] = tipo_desc
        return error_procesado

    @staticmethod
    def _agregar_errores_generales_respuesta_dian(
        resultado: Dict[str, Any],
        respuesta_dian: Dict[str, Any],
        rutas: Dict[str, Any],
    ) -> None:
        errores_string = DocumentoElectronicoService._obtener_valor_por_ruta(
            respuesta_dian, rutas.get("error_message")
        )
        if errores_string is None:
            errores_string = []
        elif isinstance(errores_string, str):
            errores_string = [errores_string]
        for error_str in errores_string:
            if not error_str:
                continue
            resultado["errores_generales"].append(
                DocumentoElectronicoService._parsear_mensaje_error_general_dian(
                    error_str
                )
            )

    @staticmethod
    def _decodificar_xml_dian_desde_ruta(
        respuesta_dian: Dict[str, Any], rutas: Dict[str, Any]
    ) -> Optional[str]:
        xml_base64 = DocumentoElectronicoService._obtener_valor_por_ruta(
            respuesta_dian, rutas.get("xml")
        )
        if not xml_base64:
            return None
        try:
            xml_bytes = base64.b64decode(xml_base64)
            return xml_bytes.decode("utf-8")
        except Exception:
            return None

    @staticmethod
    def _namespaces_ubl_cac_cbc() -> Dict[str, str]:
        return {
            "cbc": (
                "urn:oasis:names:specification:ubl:schema:xsd:"
                "CommonBasicComponents-2"
            ),
            "cac": (
                "urn:oasis:names:specification:ubl:schema:xsd:"
                "CommonAggregateComponents-2"
            ),
        }

    @staticmethod
    def _namespaces_xml_metadata_respuesta_dian() -> Dict[str, str]:
        namespaces = DocumentoElectronicoService._namespaces_ubl_cac_cbc()
        namespaces["xades"] = "http://uri.etsi.org/01903/v1.3.2#"
        return namespaces

    @staticmethod
    def _encontrar_signing_time_en_xml_respuesta_dian(
        root: ET.Element, namespaces: Dict[str, str]
    ) -> Optional[ET.Element]:
        signing_time_elem = root.find(".//xades:SigningTime", namespaces)
        if signing_time_elem is not None:
            return signing_time_elem
        for xpath in (
            ".//{http://uri.etsi.org/01903/v1.3.2#}SigningTime",
            ".//{http://uri.etsi.org/01903/v1.4.1#}SigningTime",
            ".//SigningTime",
        ):
            signing_time_elem = root.find(xpath)
            if signing_time_elem is not None:
                return signing_time_elem
        return None

    @staticmethod
    def _asignar_fecha_aceptacion_desde_signing_time(
        resultado: Dict[str, Any], signing_time_elem: Optional[ET.Element]
    ) -> None:
        if signing_time_elem is None or not signing_time_elem.text:
            return
        fecha_aceptacion = DocumentoElectronicoService._normalizar_fecha_hora_dian(
            signing_time_elem.text.strip()
        )
        if fecha_aceptacion is not None:
            resultado["fecha_hora_aceptacion"] = fecha_aceptacion

    @staticmethod
    def _id_elem_desde_document_response(
        document_response: ET.Element, namespaces: Dict[str, str]
    ) -> Optional[ET.Element]:
        document_reference = document_response.find("cac:DocumentReference", namespaces)
        if document_reference is None:
            document_reference = document_response.find("DocumentReference")
        if document_reference is None:
            return None
        id_elem = document_reference.find("cbc:ID", namespaces)
        if id_elem is None:
            id_elem = document_reference.find("ID")
        return id_elem

    @staticmethod
    def _id_elem_documento_en_referencias_xml(
        root: ET.Element, namespaces: Dict[str, str]
    ) -> Optional[ET.Element]:
        document_response = root.find(".//cac:DocumentResponse", namespaces)
        if document_response is None:
            document_response = root.find(".//DocumentResponse")
        if document_response is not None:
            id_elem = DocumentoElectronicoService._id_elem_desde_document_response(
                document_response, namespaces
            )
            if id_elem is not None and id_elem.text:
                return id_elem
        for xpath in (
            ".//cac:DocumentReference/cbc:ID",
            ".//DocumentReference/cbc:ID",
            ".//DocumentReference/ID",
        ):
            id_elem = (
                root.find(xpath, namespaces) if "cac:" in xpath else root.find(xpath)
            )
            if id_elem is not None and id_elem.text:
                return id_elem
        all_ids = root.findall(".//cbc:ID", namespaces)
        if not all_ids:
            all_ids = root.findall(".//ID")
        for candidate_id in all_ids:
            if not candidate_id.text:
                continue
            text = candidate_id.text.strip()
            if re.match(r"^[A-Za-z]+\d+$", text):
                return candidate_id
        return None

    @staticmethod
    def _aplicar_extraccion_xml_metadata_respuesta_dian(
        xml_decodificado: str, resultado: Dict[str, Any]
    ) -> None:
        try:
            root = ET.fromstring(xml_decodificado)
            namespaces = (
                DocumentoElectronicoService._namespaces_xml_metadata_respuesta_dian()
            )
            signing_time_elem = DocumentoElectronicoService._encontrar_signing_time_en_xml_respuesta_dian(
                root, namespaces
            )
            DocumentoElectronicoService._asignar_fecha_aceptacion_desde_signing_time(
                resultado, signing_time_elem
            )
            id_elem = DocumentoElectronicoService._id_elem_documento_en_referencias_xml(
                root, namespaces
            )
            if id_elem is not None and id_elem.text:
                resultado["prefijo_numero_documento"] = id_elem.text.strip()
        except Exception:
            pass

    @staticmethod
    def _finalizar_resultado_y_mensaje_respuesta_dian(
        resultado: Dict[str, Any],
    ) -> None:
        if resultado["is_valid"]:
            resultado["response_resultado"] = "Procesado"
        else:
            resultado["response_resultado"] = "Error"

        mensajes_importantes: List[str] = []
        if resultado["status_message"]:
            mensajes_importantes.append(resultado["status_message"])
        if (
            resultado["status_description"]
            and resultado["status_description"] != resultado["status_message"]
        ):
            mensajes_importantes.append(resultado["status_description"])
        for error in resultado["errores_generales"]:
            descripcion = error.get("descripcion")
            if descripcion and descripcion not in mensajes_importantes:
                mensajes_importantes.append(descripcion)
        resultado["response_mensaje"] = (
            ", ".join(mensajes_importantes) if mensajes_importantes else None
        )

    @staticmethod
    def _ejecutar_handlers_errores_generales_respuesta_dian(
        resultado: Dict[str, Any], xml_decodificado: Optional[str]
    ) -> None:
        for error_procesado in resultado["errores_generales"]:
            DocumentoElectronicoService._ejecutar_handlers_regla(
                error_procesado, xml_decodificado, resultado
            )

    @staticmethod
    def _line_id_desde_line_response_dian(
        line_response: ET.Element, namespaces: Dict[str, str]
    ) -> Optional[str]:
        line_reference = line_response.find("cac:LineReference", namespaces)
        if line_reference is None:
            line_reference = line_response.find("LineReference")
        if line_reference is None:
            return None
        line_id_elem = line_reference.find("cbc:LineID", namespaces)
        if line_id_elem is None:
            line_id_elem = line_reference.find("LineID")
        if line_id_elem is None:
            return None
        return line_id_elem.text

    @staticmethod
    def _error_linea_desde_line_response_dian(
        line_response: ET.Element, namespaces: Dict[str, str]
    ) -> Optional[Dict[str, Any]]:
        response = line_response.find("cac:Response", namespaces)
        if response is None:
            response = line_response.find("Response")
        if response is None:
            return None

        response_code_elem = response.find("cbc:ResponseCode", namespaces)
        if response_code_elem is None:
            response_code_elem = response.find("ResponseCode")
        response_code = (
            response_code_elem.text if response_code_elem is not None else None
        )
        if not response_code or response_code == "0000":
            return None

        description_elem = response.find("cbc:Description", namespaces)
        if description_elem is None:
            description_elem = response.find("Description")
        description = description_elem.text if description_elem is not None else None
        return {
            "line_id": DocumentoElectronicoService._line_id_desde_line_response_dian(
                line_response, namespaces
            ),
            "response_code": response_code,
            "description": description or "",
        }

    @staticmethod
    def _extraer_errores_por_linea_xml_dian(
        xml_decodificado: str, resultado: Dict[str, Any]
    ) -> None:
        try:
            root = ET.fromstring(xml_decodificado)
            namespaces = DocumentoElectronicoService._namespaces_ubl_cac_cbc()
            line_responses = root.findall(".//cac:LineResponse", namespaces)
            if not line_responses:
                line_responses = root.findall(".//LineResponse")

            for line_response in line_responses:
                error_linea = (
                    DocumentoElectronicoService._error_linea_desde_line_response_dian(
                        line_response, namespaces
                    )
                )
                if error_linea is not None:
                    resultado["errores_por_linea"].append(error_linea)
        except Exception as exc:
            resultado["errores_por_linea"].append(
                {
                    "line_id": None,
                    "response_code": "ERROR_PARSE_XML",
                    "description": f"Error al procesar XML de respuesta: {exc}",
                }
            )

    @staticmethod
    def _completar_documento_xml_y_cufe_resultado_dian(
        resultado: Dict[str, Any], respuesta_dian: Dict[str, Any]
    ) -> None:
        resultado["documento_xml"] = (
            DocumentoElectronicoService.extraer_documento_xml_de_respuesta_faclatam(
                respuesta_dian
            )
        )
        if not (resultado.get("cufe") or "").strip():
            resultado["cufe"] = (
                DocumentoElectronicoService._extraer_cufe_o_cude_respuesta_faclatam(
                    respuesta_dian, resultado.get("xml_document_key")
                )
            )

    @staticmethod
    def procesar_respuesta_dian(
        respuesta_dian: Dict[str, Any],
        tipo_respuesta: int = TipoRespuestaDianChoices.FACTURA,
    ) -> Dict[str, Any]:
        """Procesa la respuesta de la DIAN y extrae información estructurada, tanto para
        facturas exitosas como con errores.

        Este método procesa las respuestas de la DIAN para diferentes tipos de operaciones
        (factura, nómina, nota crédito, nota débito, etc.) usando rutas dinámicas configuradas
        en RutasRespuestaDian. Extrae:
        - Estado de validación (IsValid: "true" para exitosas, "false" para errores)
        - Código de estado (StatusCode: "00" para exitosas, otros códigos para errores)
        - Mensajes generales (ErrorMessage.string: puede contener errores, rechazos o notificaciones)
        - Errores por línea de detalle (desde XmlBase64Bytes)
        - Información del documento (CUFE, QR, prefijo, número, etc.)

        El método procesa tanto facturas exitosas (IsValid: "true") como facturas con errores (IsValid: "false").
        En ambos casos, puede haber mensajes en ErrorMessage.string (errores, rechazos o notificaciones).

        El método utiliza rutas dinámicas según el tipo de respuesta para poder procesar
        diferentes estructuras de respuesta de la DIAN (SendBillSyncResponse, SendNominaSyncResponse, etc.)

        Args:
            respuesta_dian: Diccionario con la respuesta completa de la DIAN
            tipo_respuesta: Tipo de respuesta según TipoRespuestaDianChoices.
                          Por defecto es FACTURA (1).
                          Opciones disponibles:
                          - TipoRespuestaDianChoices.FACTURA (1): Para facturas
                          - TipoRespuestaDianChoices.NOMINA (2): Para nóminas

        Returns:
            Dict con la información procesada:
            {
                "success": bool,
                "is_valid": bool,
                "status_code": str,
                "status_description": str,
                "status_message": str,
                "cufe": str,
                "qr_str": str,
                "xml_document_key": str,
                "xml_file_name": str,
                "prefijo_numero_documento": str,  # Valor original completo del XML: <cbc:ID>FE135</cbc:ID> -> "FE135"
                "prefijo": str,  # Extraído del XML: <cbc:ID>FE135</cbc:ID> -> "FE"
                "numero_documento": str,  # Extraído del XML: <cbc:ID>FE135</cbc:ID> -> "135"
                "response_resultado": str,  # "Procesado" o "Error" basado en is_valid
                "response_mensaje": str,  # Mensajes importantes concatenados por comas
                "response_object": Dict,  # Toda la respuesta sin procesar (JSON completo)
                "errores_generales": List[Dict],  # Errores de ErrorMessage.string
                "errores_por_linea": List[Dict],  # Errores extraídos del XML
                "certificate_days_left": int,
                "resolution_days_left": int,
                "send_email_success": bool,
                "urlinvoicexml": str,
                "urlinvoicepdf": str,
                "urlinvoiceattached": str,  # XML adjunto (para facturas exitosas)
                "documento_xml": str,  # XML UBL decodificado desde invoicexml
                "zipkey": str,  # Si aplica según el tipo de respuesta
                # TODO: Pendiente por implementar
                # "response_respuesta": str,  # Código respuesta
                # "request_object": Dict,  # El objeto enviado a faclatam
            }

        Raises:
            ValueError: Si el tipo_respuesta no está soportado

        Notas:
        - Los errores generales se extraen de ErrorMessage.string usando la ruta configurada
        - Los errores por línea se extraen del XML decodificado desde XmlBase64Bytes
        - El XML puede contener información detallada sobre errores en líneas específicas
        - Las rutas se obtienen dinámicamente según el tipo_respuesta usando RutasRespuestaDian
        """
        DocumentoElectronicoService._inicializar_handlers_por_defecto()
        rutas = RutasRespuestaDian.obtener_rutas(tipo_respuesta)
        resultado = (
            DocumentoElectronicoService._resultado_inicial_procesar_respuesta_dian(
                respuesta_dian
            )
        )
        DocumentoElectronicoService._rellenar_estado_respuesta_dian_desde_rutas(
            resultado, respuesta_dian, rutas
        )
        DocumentoElectronicoService._agregar_errores_generales_respuesta_dian(
            resultado, respuesta_dian, rutas
        )
        xml_decodificado = DocumentoElectronicoService._decodificar_xml_dian_desde_ruta(
            respuesta_dian, rutas
        )
        if xml_decodificado:
            DocumentoElectronicoService._aplicar_extraccion_xml_metadata_respuesta_dian(
                xml_decodificado, resultado
            )
        DocumentoElectronicoService._finalizar_resultado_y_mensaje_respuesta_dian(
            resultado
        )
        DocumentoElectronicoService._ejecutar_handlers_errores_generales_respuesta_dian(
            resultado, xml_decodificado
        )
        if xml_decodificado:
            DocumentoElectronicoService._extraer_errores_por_linea_xml_dian(
                xml_decodificado, resultado
            )
        DocumentoElectronicoService._completar_documento_xml_y_cufe_resultado_dian(
            resultado, respuesta_dian
        )
        return resultado

    # Claves base64 frecuentes en respuestas Factlatam (factura, NC/ND, eventos).
    # Prioridad: AttachedDocument (ZIP/sobre DIAN) sobre Invoice suelto.
    CLAVES_XML_FACTLATAM = (
        "attacheddocument",
        "invoicexml",
        "unsignedinvoicexml",
        "applicationresponsexml",
        "xml",
        "XmlBase64Bytes",
        "xmlBase64Bytes",
    )
    # Raíces UBL propias del documento electrónico (preferidas frente a ApplicationResponse).
    RAICES_XML_DOCUMENTO = (
        "Invoice",
        "CreditNote",
        "DebitNote",
        "AttachedDocument",
    )

    @staticmethod
    def _decodificar_xml_base64_faclatam(valor: Optional[str]) -> Optional[str]:
        if not valor or not isinstance(valor, str):
            return None

        raw = valor.strip()
        if not raw:
            return None

        try:
            xml_bytes = base64.b64decode(raw, validate=False)
            xml_str = xml_bytes.decode("utf-8").strip()
        except Exception:
            return None

        if not xml_str.startswith("<"):
            return None

        return xml_str

    @staticmethod
    def _es_xml_documento_principal(xml_str: str) -> bool:
        cabeza = (xml_str or "")[:400]
        return any(
            f"<{raiz}" in cabeza or f":{raiz}" in cabeza
            for raiz in DocumentoElectronicoService.RAICES_XML_DOCUMENTO
        )

    @staticmethod
    def _debe_reemplazar_documento_xml(
        xml_actual: Optional[str], xml_nuevo: str
    ) -> bool:
        actual = (xml_actual or "").strip()
        if not actual:
            return True
        if DocumentoElectronicoService._es_xml_documento_principal(xml_nuevo):
            return True
        # No reemplazar Invoice/NC/ND/AttachedDocument por ApplicationResponse de eventos.
        if DocumentoElectronicoService._es_xml_documento_principal(actual):
            return False
        return True

    @staticmethod
    def _recolectar_xml_faclatam(payload: Any, candidatos: list) -> None:
        if not isinstance(payload, dict):
            return
        for clave in DocumentoElectronicoService.CLAVES_XML_FACTLATAM:
            xml_str = DocumentoElectronicoService._decodificar_xml_base64_faclatam(
                payload.get(clave)
            )
            if xml_str:
                candidatos.append(xml_str)

    @staticmethod
    def _xml_por_ruta_respuesta(respuesta_dian) -> Optional[str]:
        try:
            rutas = RutasRespuestaDian.obtener_rutas(TipoRespuestaDianChoices.FACTURA)
            xml_ruta = DocumentoElectronicoService._obtener_valor_por_ruta(
                respuesta_dian, rutas.get("xml")
            )
            return DocumentoElectronicoService._decodificar_xml_base64_faclatam(
                xml_ruta if isinstance(xml_ruta, str) else None
            )
        except Exception:
            return None

    @staticmethod
    def extraer_documento_xml_de_respuesta_faclatam(
        respuesta_dian: Optional[Dict[str, Any]],
    ) -> Optional[str]:
        """Extrae XML UBL desde cualquier respuesta Factlatam (factura, notas, eventos).

        Prioridad: attacheddocument → invoicexml → unsignedinvoicexml →
        applicationresponsexml → xml → XmlBase64Bytes (raíz o ResponseDian).
        """
        if not isinstance(respuesta_dian, dict):
            return None

        candidatos: list[str] = []
        DocumentoElectronicoService._recolectar_xml_faclatam(respuesta_dian, candidatos)
        DocumentoElectronicoService._recolectar_xml_faclatam(
            respuesta_dian.get("response"), candidatos
        )
        xml_ruta = DocumentoElectronicoService._xml_por_ruta_respuesta(respuesta_dian)
        if xml_ruta:
            candidatos.append(xml_ruta)

        if not candidatos:
            return None

        for xml_str in candidatos:
            if DocumentoElectronicoService._es_xml_documento_principal(xml_str):
                return xml_str

        return candidatos[0]

    @staticmethod
    def persistir_documento_xml_desde_respuesta_faclatam(
        *,
        db_alias: str,
        document_id: int,
        response_data: Optional[Dict[str, Any]],
    ) -> bool:
        """Guarda XML de cualquier respuesta Factlatam en
        DocumentoElectronico.documento_xml.

        Returns:
            True si se actualizó el XML; False si no había XML o no debió reemplazarse.
        """
        from ewoa.inventory.models.documentos import DocumentoElectronico

        xml_nuevo = (
            DocumentoElectronicoService.extraer_documento_xml_de_respuesta_faclatam(
                response_data
            )
        )
        if not xml_nuevo:
            return False

        documento_electronico = (
            DocumentoElectronico.objects.using(db_alias)
            .filter(documento_id=document_id)
            .order_by("-created_at")
            .first()
        )
        if not documento_electronico:
            return False

        if not DocumentoElectronicoService._debe_reemplazar_documento_xml(
            documento_electronico.documento_xml, xml_nuevo
        ):
            return False

        documento_electronico.documento_xml = xml_nuevo
        documento_electronico.save(using=db_alias, update_fields=["documento_xml"])
        return True

    @staticmethod
    def _response_object_como_dict(response_object):
        if not isinstance(response_object, str):
            return response_object
        try:
            import json

            return json.loads(response_object)
        except (TypeError, ValueError):
            return {}

    @staticmethod
    def _nombre_xml_desde_url(response_object) -> Optional[str]:
        if not isinstance(response_object, dict):
            return None
        url_xml = (response_object.get("urlinvoicexml") or "").strip()
        if not url_xml:
            return None
        if url_xml.lower().endswith(".xml"):
            return url_xml
        return f"{url_xml}.xml"

    @staticmethod
    def _nombre_xml_desde_documento(documento, documento_electronico) -> str:
        prefijo = (getattr(documento, "prefijo", None) or "").strip()
        numero = getattr(documento, "numero_documento", None)
        if prefijo or numero is not None:
            return f"{prefijo}{numero or ''}.xml"

        consecutivo = (documento_electronico.consecutivo_documento or "").strip()
        if consecutivo:
            return f"{consecutivo}.xml"

        return f"documento_{documento.id}.xml"

    @staticmethod
    def _resolver_nombre_archivo_xml_descarga(
        documento_electronico,
        *,
        documento=None,
    ) -> str:
        documento = documento or documento_electronico.documento
        response_object = DocumentoElectronicoService._response_object_como_dict(
            documento_electronico.response_object
        )
        nombre = DocumentoElectronicoService._nombre_xml_desde_url(response_object)
        if nombre:
            return nombre
        return DocumentoElectronicoService._nombre_xml_desde_documento(
            documento, documento_electronico
        )

    @staticmethod
    def descargar_xml_documento(user, documento_id: int) -> Tuple[bytes, str, str]:
        from ewoa.inventory.errors.errores_documento_electronico import (
            DocumentoElectronicoXmlNoDisponibleError,
        )
        from ewoa.inventory.models.documentos import DocumentoElectronico
        from ewoa.inventory.services.documento_services import DocumentoService

        DocumentoService.get_documento_by_id(user, documento_id)

        documento_electronico = (
            DocumentoElectronico.objects.filter(documento_id=documento_id)
            .select_related("documento")
            .order_by("-created_at")
            .first()
        )
        xml_str = (
            (documento_electronico.documento_xml or "").strip()
            if documento_electronico
            else ""
        )
        if not xml_str:
            raise DocumentoElectronicoXmlNoDisponibleError()

        filename = DocumentoElectronicoService._resolver_nombre_archivo_xml_descarga(
            documento_electronico
        )
        return BytesIO(xml_str.encode("utf-8")), filename, "application/xml"

    @staticmethod
    def _extraer_qr_str_de_respuesta_faclatam(data: Any) -> Optional[str]:
        """
        Obtiene QRStr desde respuesta Faclatam/DIAN (raíz o anidada en ResponseDian).
        """
        import json

        from ewoa.inventory.constants.documento_electronico_constants import (
            RutasRespuestaDian,
            TipoRespuestaDianChoices,
        )

        if isinstance(data, str):
            try:
                data = json.loads(data)
            except (json.JSONDecodeError, TypeError):
                return None

        if not isinstance(data, dict):
            return None

        for key in ("QRStr", "qr_str"):
            qr_str = data.get(key)
            if isinstance(qr_str, str) and qr_str.strip():
                return qr_str.strip()

        rutas = RutasRespuestaDian.obtener_rutas(TipoRespuestaDianChoices.FACTURA)
        qr_path = rutas.get("qr_str")
        if qr_path:
            nested = DocumentoElectronicoService._obtener_valor_por_ruta(data, qr_path)
            if isinstance(nested, str) and nested.strip():
                return nested.strip()

        return None

    @staticmethod
    def _texto_campo_cufe(val: Any) -> str:
        if val is None or isinstance(val, dict):
            return ""
        if isinstance(val, str):
            return val.strip()
        return str(val).strip()

    @staticmethod
    def _cufe_en_respuesta(respuesta_dian: Dict[str, Any]) -> str:
        fuentes = (respuesta_dian, respuesta_dian.get("response"))
        for fuente in fuentes:
            if not isinstance(fuente, dict):
                continue
            for clave in ("cufe", "CUFE", "cude", "CUDE"):
                texto = DocumentoElectronicoService._texto_campo_cufe(fuente.get(clave))
                if texto:
                    return texto
        return ""

    @staticmethod
    def _extraer_cufe_o_cude_respuesta_faclatam(
        respuesta_dian: Optional[Dict[str, Any]],
        xml_document_key: Optional[Any] = None,
    ) -> str:
        """CUFE en FV; CUDE en NC/ND.

        Faclatam también puede enviar solo XmlDocumentKey.
        """
        if not respuesta_dian:
            return ""

        texto = DocumentoElectronicoService._cufe_en_respuesta(respuesta_dian)
        if texto:
            return texto
        return DocumentoElectronicoService._texto_campo_cufe(xml_document_key)

    @staticmethod
    def _construir_qr_url_desde_cufe(cufe: Optional[str]) -> Optional[str]:
        cufe_limpio = (cufe or "").strip()
        if not cufe_limpio:
            return None

        from ewoa.inventory.constants.documento_electronico_constants import (
            DIAN_QR_SEARCH_URL_TEMPLATE,
        )

        return DIAN_QR_SEARCH_URL_TEMPLATE.format(cufe=cufe_limpio)

    @staticmethod
    def _documento_autorizado_por_dian(documento_electronico) -> bool:
        from ewoa.inventory.models.documentos import EstadoEnvioChoices

        tiene_cufe = bool((documento_electronico.cufe or "").strip())
        if not tiene_cufe:
            return False

        respuesta = (documento_electronico.response_respuesta or "").strip()
        if respuesta == "00":
            return True

        # Envío por otra vía (p. ej. send-event-data): ENVIADO + CUFE sin response_respuesta.
        if documento_electronico.estado_envio == EstadoEnvioChoices.ENVIADO:
            return True

        return False

    @staticmethod
    def obtener_qr_str_si_procesado(documento_electronico) -> Optional[str]:
        """Devuelve QRStr de la respuesta DIAN solo si el documento fue autorizado.

        Requiere CUFE y (response_respuesta=00 o estado_envio=ENVIADO). Busca QRStr en
        response_object, peticiones Faclatam invoice y, como último recurso, construye
        la URL DIAN a partir del CUFE.
        """
        if not documento_electronico:
            return None

        if not DocumentoElectronicoService._documento_autorizado_por_dian(
            documento_electronico
        ):
            return None

        qr_str = DocumentoElectronicoService._extraer_qr_str_de_respuesta_faclatam(
            documento_electronico.response_object
        )
        if qr_str:
            return qr_str

        documento_id = getattr(documento_electronico, "documento_id", None)
        if documento_id:
            from ewoa.inventory.constants.documento_electronico_constants import (
                ENDPOINT_INVOICE,
            )
            from ewoa.inventory.models.faclatam import (
                FaclatamPeticion,
                FaclatamPeticionEstado,
            )

            peticiones = FaclatamPeticion.objects.filter(
                documento_id=documento_id,
                endpoint=ENDPOINT_INVOICE,
                estado=FaclatamPeticionEstado.COMPLETADO,
            ).order_by("-id")[:5]
            for peticion in peticiones:
                qr_str = (
                    DocumentoElectronicoService._extraer_qr_str_de_respuesta_faclatam(
                        peticion.respuesta
                    )
                )
                if qr_str:
                    return qr_str

        return DocumentoElectronicoService._construir_qr_url_desde_cufe(
            documento_electronico.cufe
        )
