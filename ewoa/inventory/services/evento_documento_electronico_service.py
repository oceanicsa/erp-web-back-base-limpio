"""
Servicio para enviar eventos DIAN de documentos electrónicos (Factura de Compra).
Procesa eventos secuencialmente, validando reglas de negocio antes de cada envío.
Usa select_for_update para evitar condiciones de carrera en envíos concurrentes.
"""

import base64
import logging
from typing import Any, Dict, List, Optional

from django.db import transaction
from django.utils import timezone

from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.inventory.constants.evento_documento_electronico_constants import (
    ACEPTACION_EXPRESA,
    ACEPTACION_TACITA,
    ACUSE_RECIBIDO,
    EVENTOS_PERMITIDOS_COMPRA,
    EVENTOS_PERMITIDOS_VENTA,
    RECIBO_BIEN,
    RECLAMO,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_evento_documento_electronico import (
    EventoAceptacionTacitaNoAplicaError,
    EventoDocumentoEnUsoError,
    EventoDocumentoEstadoInvalidoError,
    EventoDocumentoNoCreditoError,
    EventoDocumentoNoElectronicoError,
    EventoDocumentoNoEncontradoError,
    EventoNoPermitidoParaTipoDocumentoError,
    EventoSinCufeNiXmlError,
    EventoXmlSinAttachedDocumentError,
)
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoElectronico,
    EstadoEnvioChoices,
)
from ewoa.inventory.models.evento_documento_electronico import (
    DocumentoElectronicoEvento,
    DocumentoElectronicoLogEvento,
)
from ewoa.inventory.models.forma_pago import ValoresMetodoDePagoDian
from ewoa.inventory.services.faclatam_evento_client import (
    FaclatamEventoClient,
    FaclatamEventoError,
)
from ewoa.inventory.services.faclatam_service import FaclatamService
from ewoa.inventory.validators.evento_secuencia_validator import (
    EventoSecuenciaValidator,
)

logger = logging.getLogger(__name__)


class EventoDocumentoElectronicoService:
    """
    Servicio para enviar eventos DIAN en documentos electrónicos.
    Valida documento, secuencia y envía eventos uno por uno.
    """

    def __init__(self, documento_id: int, user=None):
        self.documento_id = documento_id
        self.user = user
        self.documento: Optional[Documento] = None
        self.documento_electronico: Optional[DocumentoElectronico] = None

    def _validar_documento(self) -> None:
        """Valida que el documento exista, sea electrónico, tenga CUFE o XML y sea a crédito."""
        try:
            # Primero obtener el documento sin select_for_update para evitar problemas con outer joins
            self.documento = Documento.objects.select_related(
                "forma_de_pago", "tipo_de_documento"
            ).get(id=self.documento_id, anulado=False)
        except Documento.DoesNotExist:
            raise EventoDocumentoNoEncontradoError()

        if not self.documento.tipo_de_documento.es_documento_electronico:
            raise EventoDocumentoNoElectronicoError()

        # Obtener documento electrónico
        self.documento_electronico = (
            self.documento.documentos_electronicos.select_related("documento").first()
        )
        if not self.documento_electronico:
            raise EventoDocumentoNoElectronicoError()

        # Ahora aplicar select_for_update solo al documento principal (sin joins)
        self.documento = Documento.objects.select_for_update(nowait=True).get(
            id=self.documento_id, anulado=False
        )

        # Debe tener CUFE o XML
        cufe = (self.documento_electronico.cufe or "").strip()
        xml = (self.documento_electronico.documento_xml or "").strip()
        if not cufe and not xml:
            raise EventoSinCufeNiXmlError()

        # Debe ser factura a crédito
        forma_pago = self.documento.forma_de_pago
        if (
            not forma_pago
            or forma_pago.metodo_pago_dian != ValoresMetodoDePagoDian.CREDITO
        ):
            raise EventoDocumentoNoCreditoError()

        # Debe estar enviado a DIAN para recibir eventos
        if self.documento_electronico.estado_envio != EstadoEnvioChoices.ENVIADO:
            raise EventoDocumentoEstadoInvalidoError()

        # Solo Factura de Venta (1) o Factura de Compra (4)
        clase = self.documento.tipo_de_documento.clase_documento
        if clase not in (
            TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        ):
            raise EventoNoPermitidoParaTipoDocumentoError(
                message=(
                    "Solo Factura de Venta y Factura de Compra permiten envío de "
                    "eventos de recepción electrónica (no NC, ND, doc. soporte u otros)."
                )
            )

    def _obtener_xml_base64(self) -> tuple:
        """Obtiene el XML en base64. Retorna (base64_str, nombre_archivo)."""
        xml = (self.documento_electronico.documento_xml or "").strip()
        if not xml:
            raise EventoXmlSinAttachedDocumentError()

        # El XML puede venir como texto o necesitar extracción de AttachedDocument
        # Por simplicidad asumimos que documento_xml es el contenido del XML
        try:
            encoded = base64.b64encode(xml.encode("utf-8")).decode("ascii")
        except Exception as e:
            logger.exception("Error al codificar XML a base64: %s", e)
            raise EventoXmlSinAttachedDocumentError()

        prefijo = self.documento.prefijo or "FE"
        numero = self.documento.numero_documento or 0
        nombre = f"{prefijo}_{numero}.xml"
        return encoded, nombre

    def _validar_tipo_evento_por_tipo_documento(self, tipo_evento: int) -> None:
        """
        Restricción por tipo de documento (venta/compra), sin secuencia ni plazo.

        El path real de envío usa EventoSecuenciaValidator.validar_evento (reglas completas).
        Este método se mantiene para tests/compatibilidad de “¿clase permite el tipo?”.
        """
        validator = EventoSecuenciaValidator(self.documento_electronico)

        if not validator.es_documento_recepcion_soportado():
            raise EventoNoPermitidoParaTipoDocumentoError(
                message=(
                    "Solo Factura de Venta y Factura de Compra permiten envío de "
                    "eventos de recepción electrónica."
                )
            )

        if validator.es_factura_compra():
            if tipo_evento == ACEPTACION_TACITA:
                raise EventoAceptacionTacitaNoAplicaError()
            if tipo_evento not in EVENTOS_PERMITIDOS_COMPRA:
                raise EventoNoPermitidoParaTipoDocumentoError(
                    message="Este evento no está permitido para factura de compra"
                )
            return

        # Factura de venta
        if tipo_evento not in EVENTOS_PERMITIDOS_VENTA:
            raise EventoNoPermitidoParaTipoDocumentoError(
                message="Este evento no está permitido para facturas de venta"
            )

    def enviar_eventos(
        self, eventos: List[Dict[str, Any]], usar_xml: bool = False
    ) -> Dict[str, Any]:
        """
        Envía una lista de eventos secuencialmente.
        eventos: [{"tipo": 1}, {"tipo": 2, "tipo_rechazo": 2}, ...]
        usar_xml: Si es True, fuerza el uso de XML incluso si hay CUFE disponible
        Retorna: {"enviados": [...], "errores": [...], "data": {...}}
        Usa transacción y select_for_update para evitar condiciones de carrera.
        """
        from django.db import OperationalError

        try:
            with transaction.atomic(using=resolve_tenant_db_alias(self.user)):
                self._validar_documento()
                return self._enviar_eventos_impl(eventos, usar_xml=usar_xml)
        except OperationalError as e:
            if "could not obtain lock" in str(e).lower() or "lock" in str(e).lower():
                logger.warning(
                    "Documento %s en uso por otra transacción (eventos)",
                    self.documento_id,
                )
                raise EventoDocumentoEnUsoError()
            raise

    def _enviar_eventos_impl(
        self, eventos: List[Dict[str, Any]], usar_xml: bool = False
    ) -> Dict[str, Any]:
        """Implementación interna de envío de eventos (dentro de transacción).
        Envía eventos usando SQS para procesamiento asíncrono.

        Args:
            eventos: Lista de eventos a enviar
            usar_xml: Si es True, fuerza el uso de XML incluso si hay CUFE disponible
        """
        validator = EventoSecuenciaValidator(self.documento_electronico)
        faclatam_service = FaclatamService()

        cufe = (self.documento_electronico.cufe or "").strip()
        xml = (self.documento_electronico.documento_xml or "").strip()

        # Determinar método de envío:
        # - Si usar_xml=True, usar XML (si está disponible)
        # - Si usar_xml=False y hay CUFE, usar CUFE
        # - Si usar_xml=False y no hay CUFE pero hay XML, usar XML
        if usar_xml:
            if not xml:
                raise EventoSinCufeNiXmlError()  # O crear un error específico para XML no disponible
            usar_cufe = False
        else:
            usar_cufe = bool(cufe)

        enviados = []
        errores = []
        # Solo enviamos el primer evento a SQS; el resto se encola desde el callback uno por uno
        if not eventos:
            return {
                "enviados": [],
                "errores": [],
                "data": {
                    "documento_id": self.documento_id,
                    "total_enviados": 0,
                    "total_errores": 0,
                },
            }

        # Si el combo repite eventos ya enviados (Acuse+Recibo ya en DIAN y
        # vuelven a mandar Acuse+Recibo+Expresa), solo quedan los pendientes.
        try:
            eventos = validator.filtrar_eventos_pendientes(eventos)
        except Exception as e:
            code = getattr(e, "default_code", "EVENTO_DOC_000")
            msg = str(e)
            if hasattr(e, "detail") and isinstance(e.detail, dict):
                msg = e.detail.get("message", msg)
            return {
                "enviados": [],
                "errores": [{"index": 0, "error": msg, "code": code}],
                "data": {
                    "documento_id": self.documento_id,
                    "total_enviados": 0,
                    "total_errores": 1,
                },
            }

        if not eventos:
            return {
                "enviados": [],
                "errores": [
                    {
                        "index": 0,
                        "error": (
                            "No hay eventos pendientes por enviar: los del combo "
                            "ya están registrados."
                        ),
                        "code": "EVENTO_DOC_006",
                    }
                ],
                "data": {
                    "documento_id": self.documento_id,
                    "total_enviados": 0,
                    "total_errores": 1,
                    "omitidos_ya_enviados": True,
                },
            }

        ev = eventos[0]
        idx = 0
        tipo = ev.get("tipo")
        tipo_rechazo = ev.get("tipo_rechazo")

        if tipo is None:
            errores.append(
                {
                    "index": idx,
                    "error": "Campo 'tipo' es requerido",
                    "code": "EVENTO_DOC_012",
                }
            )
            return {
                "enviados": enviados,
                "errores": errores,
                "data": {
                    "documento_id": self.documento_id,
                    "total_enviados": len(enviados),
                    "total_errores": len(errores),
                },
            }

        try:
            tipo = int(tipo)
        except (ValueError, TypeError):
            errores.append(
                {
                    "index": idx,
                    "error": "tipo debe ser un entero válido",
                    "code": "EVENTO_DOC_013",
                }
            )
            return {
                "enviados": enviados,
                "errores": errores,
                "data": {
                    "documento_id": self.documento_id,
                    "total_enviados": len(enviados),
                    "total_errores": len(errores),
                },
            }

        try:
            # Valida toda la cadena pendiente antes de encolar el primero
            validator.validar_cadena(eventos)
        except Exception as e:
            code = getattr(e, "default_code", "EVENTO_DOC_000")
            msg = str(e)
            if hasattr(e, "detail") and isinstance(e.detail, dict):
                msg = e.detail.get("message", msg)
            errores.append(
                {
                    "index": 0,
                    "tipo": tipo,
                    "error": msg,
                    "code": code,
                }
            )
            return {
                "enviados": enviados,
                "errores": errores,
                "data": {
                    "documento_id": self.documento_id,
                    "total_enviados": len(enviados),
                    "total_errores": len(errores),
                },
            }

        eventos_siguientes = None
        if len(eventos) > 1:
            eventos_siguientes = [
                {"tipo": e.get("tipo"), "tipo_rechazo": e.get("tipo_rechazo")}
                for e in eventos[1:]
            ]

        try:
            if usar_cufe:
                endpoint = "send-event-data"
                payload = {"event_id": tipo, "document_reference": {"cufe": cufe}}
                if tipo == RECLAMO and tipo_rechazo:
                    payload["type_rejection_id"] = tipo_rechazo
            else:
                endpoint = "send-event"
                base64_xml, nombre_archivo = self._obtener_xml_base64()
                payload = {
                    "event_id": tipo,
                    "base64_attacheddocument_name": nombre_archivo,
                    "base64_attacheddocument": base64_xml,
                    "sendmail": True,
                }
                if tipo == RECLAMO and tipo_rechazo:
                    payload["type_rejection_id"] = tipo_rechazo

            if eventos_siguientes:
                payload["usar_xml_eventos"] = usar_xml

            resultado = faclatam_service.enviar_peticion(
                documento_id=self.documento_id,
                payload=payload,
                endpoint=endpoint,
                user=self.user,
                method="POST",
                eventos_siguientes=eventos_siguientes,
            )

            enviados.append(
                {
                    "tipo": tipo,
                    "tipo_rechazo": tipo_rechazo,
                    "peticion_id": resultado.get("id"),
                    "mensaje": "Evento(s) enviado(s) a cola SQS; los siguientes se procesarán tras cada callback.",
                }
            )

            tipo_rechazo_obj = None
            if tipo_rechazo:
                from ewoa.inventory.models.evento_documento_electronico import (
                    DianTipoRechazoEvento,
                )

                try:
                    tipo_rechazo_obj = DianTipoRechazoEvento.objects.get(
                        id=tipo_rechazo
                    )
                except DianTipoRechazoEvento.DoesNotExist:
                    pass

            DocumentoElectronicoLogEvento.objects.create(
                documento=self.documento,
                documento_electronico=self.documento_electronico,
                tipo_evento=tipo,
                tipo_rechazo=tipo_rechazo_obj,
                fecha_hora=timezone.now(),
                exito=True,
                mensaje_respuesta="Evento enviado a cola SQS",
                payload_enviado=payload,
                response_recibido={
                    "peticion_id": resultado.get("id"),
                    "estado": resultado.get("estado"),
                },
            )

        except Exception as e:
            mensaje = str(e)
            logger.exception(
                "Error inesperado enviando evento a SQS: doc_id=%s tipo=%s",
                self.documento_id,
                tipo,
            )
            errores.append(
                {
                    "index": idx,
                    "tipo": tipo,
                    "error": mensaje,
                    "code": "FACLATAM_ERROR",
                }
            )
            tipo_rechazo_obj = None
            if tipo_rechazo:
                from ewoa.inventory.models.evento_documento_electronico import (
                    DianTipoRechazoEvento,
                )

                try:
                    tipo_rechazo_obj = DianTipoRechazoEvento.objects.get(
                        id=tipo_rechazo
                    )
                except DianTipoRechazoEvento.DoesNotExist:
                    pass

            DocumentoElectronicoLogEvento.objects.create(
                documento=self.documento,
                documento_electronico=self.documento_electronico,
                tipo_evento=tipo,
                tipo_rechazo=tipo_rechazo_obj,
                fecha_hora=timezone.now(),
                exito=False,
                mensaje_respuesta=mensaje,
                payload_enviado=(
                    {"event_id": tipo, "type_rejection_id": tipo_rechazo}
                    if tipo == RECLAMO
                    else {"event_id": tipo}
                ),
                response_recibido={"error": mensaje},
            )

        return {
            "enviados": enviados,
            "errores": errores,
            "data": {
                "documento_id": self.documento_id,
                "total_enviados": len(enviados),
                "total_errores": len(errores),
            },
        }
