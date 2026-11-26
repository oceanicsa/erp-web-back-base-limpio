"""
Impresión de comprobante de pago POS vía PrintNode (ticket ESC/POS).
"""

from __future__ import annotations

import logging
from typing import Any

from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.pos.errors.errores_documento_comanda import DocumentoComandaPrintnodeError
from ewoa.pos.services.escpos_comprobante_pago import (
    build_escpos_comprobante_pago_bytes,
)
from ewoa.pos.services.pos_printnode_bodega import (
    resolver_bodega_id_desde_documento,
    resolver_impresora_bodega,
)
from ewoa.pos.services.pos_impresion_transport import send_pos_raw_ticket

logger = logging.getLogger(__name__)


class DocumentoComprobantePagoImpresionPrintnodeService:
    """Envía el comprobante de pago a PrintNode si la bodega tiene impresora."""

    @staticmethod
    def _validate_permissions(user) -> None:
        DocumentoService.validate_permissions(user, "read")

    @classmethod
    def ejecutar_si_impresora(cls, user, documento_id: int) -> dict[str, Any] | None:
        """
        Imprime vía PrintNode solo si hay impresora en la bodega del documento.
        Retorna None si no hay impresora (no es error).
        """
        cls._validate_permissions(user)

        try:
            documento = Documento.objects.select_related(
                "tipo_de_documento",
                "tercero",
                "vendedor",
                "mesa",
                "mesa__seccion_bodega",
                "mesa__seccion_bodega__bodega",
            ).get(pk=documento_id)
        except Documento.DoesNotExist:
            logger.warning(
                "Comprobante pago PrintNode omitido: documento %s no existe",
                documento_id,
            )
            return None

        bodega_id = resolver_bodega_id_desde_documento(documento)
        impresora = resolver_impresora_bodega(bodega_id)
        if not impresora:
            return None

        printer_id, printer_name = impresora
        request_ctx = type(
            "ComprobantePagoEscposRequest",
            (),
            {"user": user, "GET": {"formato": "comprobante_pago_pdf"}},
        )()
        context = DocumentoImpresionService._preparar_contexto(documento, request_ctx)
        ticket = build_escpos_comprobante_pago_bytes(context)

        try:
            job_id = send_pos_raw_ticket(
                user,
                printer_id,
                ticket,
                title="Comprobante pago POS",
                documento_id=documento_id,
            )
        except ValueError as exc:
            raise DocumentoComandaPrintnodeError(
                detail={
                    "message": str(exc),
                    "errors": [{"code": "PRINTNODE_CONFIG", "message": str(exc)}],
                }
            ) from exc
        except RuntimeError as exc:
            raise DocumentoComandaPrintnodeError(
                detail={
                    "message": "PrintNode rechazó o no respondió correctamente",
                    "errors": [{"code": "PRINTNODE_HTTP", "message": str(exc)}],
                }
            ) from exc

        return {
            "printer_id": printer_id,
            "nombre_impresora": printer_name,
            "printnode_job_id": job_id,
        }
