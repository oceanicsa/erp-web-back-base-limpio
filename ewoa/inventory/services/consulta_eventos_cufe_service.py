"""
Servicio para consultar eventos DIAN registrados para un documento por CUFE.
Sincroniza eventos reportados por Faclatam con DocumentoElectronicoEvento.
"""

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from django.db import transaction
from django.utils import timezone

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_faclatam import (
    FaclatamError,
    FaclatamValidationError,
)
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoElectronico,
    EstadoEnvioChoices,
)
from ewoa.inventory.models.evento_documento_electronico import (
    DocumentoElectronicoEvento,
    TipoEventoDianChoices,
)
from ewoa.inventory.services.faclatam_service import FaclatamService

logger = logging.getLogger(__name__)

# Mapeo código DIAN (Faclatam) -> TipoEventoDianChoices
# 030: Acuse Recibido, 031: Reclamo, 032: Recibo Bien, 033: Aceptación Expresa, 034: Aceptación Tácita
DIAN_CODE_TO_TIPO_EVENTO: Dict[str, int] = {
    "030": TipoEventoDianChoices.ACUSE_RECIBIDO,
    "031": TipoEventoDianChoices.RECLAMO,
    "032": TipoEventoDianChoices.RECIBO_BIEN,
    "033": TipoEventoDianChoices.ACEPTACION_EXPRESA,
    "034": TipoEventoDianChoices.ACEPTACION_TACITA,
}


class ConsultaEventosCufeError(Exception):
    """Error al consultar eventos por CUFE."""

    def __init__(
        self,
        mensaje: str,
        detalle: Optional[Dict] = None,
        solucion: Optional[str] = None,
    ):
        self.mensaje = mensaje
        self.detalle = detalle or {}
        self.solucion = solucion or ""
        super().__init__(mensaje)


class ConsultaEventosCufeService:
    """
    Consulta los eventos de aceptación registrados en DIAN para un documento por CUFE.
    Registra en DocumentoElectronicoEvento los eventos que no existan localmente.
    """

    def __init__(self, documento_id: int, user=None):
        self.documento_id = documento_id
        self.user = user
        self.documento: Optional[Documento] = None
        self.documento_electronico: Optional[DocumentoElectronico] = None

    def consultar(self) -> Dict[str, Any]:
        """
        Consulta eventos en Faclatam y registra los nuevos en DB.

        Returns:
            Dict con eventos_registrados, eventos_existentes, total, message.
        """
        self._cargar_documento_electronico()
        return self._faclatam_consultar_y_registrar_eventos()

    def _cargar_documento_electronico(self) -> None:
        """Valida y carga documento electrónico con CUFE."""
        try:
            self.documento = Documento.objects.get(id=self.documento_id, anulado=False)
        except Documento.DoesNotExist:
            raise ConsultaEventosCufeError(
                f"No existe documento con Id {self.documento_id}"
            )

        self.documento_electronico = (
            self.documento.documentos_electronicos.select_related("documento").first()
        )
        if not self.documento_electronico:
            raise ConsultaEventosCufeError(
                f"Documento {self.documento_id} no tiene documento electrónico"
            )

        if self.documento_electronico.estado_envio != EstadoEnvioChoices.ENVIADO:
            raise ConsultaEventosCufeError(
                "Para consultar eventos del documento, primero debe ser enviado a la DIAN",
                solucion="Envíe el documento electrónico a la DIAN desde la opción de envío correspondiente y vuelva a consultar los eventos una vez enviado.",
            )

        cufe = (self.documento_electronico.cufe or "").strip()
        if not cufe:
            raise ConsultaEventosCufeError(
                f"Documento no tiene CUFE: Id {self.documento_id}"
            )

        # Solo el emisor consulta recepción: Factura de Venta (clase 1)
        tipo_doc = self.documento.tipo_de_documento
        if (
            not tipo_doc
            or tipo_doc.clase_documento != TipoDocumentoConstants.CLASE_FACTURA_VENTA
        ):
            raise ConsultaEventosCufeError(
                "La consulta de eventos de recepción electrónica solo aplica a "
                "Factura de Venta (emisor).",
                solucion=(
                    "Use esta opción en facturas de venta a crédito enviadas a DIAN. "
                    "En factura de compra no se consulta; se envían los eventos."
                ),
            )

    def _faclatam_consultar_y_registrar_eventos(self) -> Dict[str, Any]:
        """
        Envía la consulta de eventos por CUFE a la cola SQS (asíncrono).
        La respuesta se procesará en el callback de Faclatam.

        Returns:
            Dict con información de la petición encolada (id, estado, sqs_message_id, message)
        """
        cufe = (self.documento_electronico.cufe or "").strip()

        try:
            # Enviar consulta a cola SQS (asíncrono)
            # Pasar el user para obtener company_id desde usuario.empresa
            result = FaclatamService.consultar_eventos_cufe_por_cola(
                cufe=cufe,
                user=self.user,  # Pasar el user para obtener company_id desde usuario.empresa
                documento_id=self.documento_id,
            )

            peticion_id = result.get("id")
            estado = result.get("estado", "PENDIENTE")
            sqs_message_id = result.get("sqs_message_id")

            logger.info(
                "Consulta eventos CUFE encolada - documento_id=%s cufe=%s peticion_id=%s sqs_message_id=%s",
                self.documento_id,
                cufe[:20],
                peticion_id,
                sqs_message_id,
            )

            return {
                "eventos_registrados": [],
                "eventos_existentes": [],
                "total": 0,
                "message": f"Se ha iniciado la consulta de eventos del documento, se actualizará en un momento.",
                "peticion_id": peticion_id,
                "estado": estado,
                "sqs_message_id": sqs_message_id,
            }
        except (FaclatamError, FaclatamValidationError) as e:
            detalle = {}
            if hasattr(e, "detail"):
                detalle = e.detail
            elif hasattr(e, "mensaje"):
                detalle = {"mensaje": e.mensaje}
            raise ConsultaEventosCufeError(str(e), detalle)
