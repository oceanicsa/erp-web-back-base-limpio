"""
Impresión de precuenta POS vía PrintNode (ticket ESC/POS).
"""

from __future__ import annotations

from typing import Any

from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.pos.errors.errores_documento_comanda import (
    DocumentoComandaNotFoundError,
    DocumentoComandaPermissionError,
    DocumentoComandaPrintnodeError,
    DocumentoComandaValidacionError,
)
from ewoa.pos.services.escpos_precuenta import build_escpos_precuenta_bytes
from ewoa.pos.services.pos_documento_services import PosDocumentoService
from ewoa.pos.services.pos_printnode_bodega import (
    resolver_bodega_id_desde_documento,
    resolver_impresora_bodega,
)
from ewoa.pos.services.pos_impresion_transport import send_pos_raw_ticket


class DocumentoPrecuentaImpresionPrintnodeService:
    """Envía la precuenta del documento a la impresora PrintNode de la bodega."""

    @staticmethod
    def _validate_permissions(user) -> None:
        DocumentoService.validate_permissions(user, "update")

    @classmethod
    def _resolver_impresora(cls, bodega_id: int | None) -> tuple[int, str]:
        impresora = resolver_impresora_bodega(bodega_id)
        if impresora:
            return impresora

        raise DocumentoComandaValidacionError(
            detail={
                "message": "No hay impresora PrintNode configurada para la bodega",
                "errors": [
                    {
                        "code": "POS_PRECuenta_001",
                        "message": "Configure una impresora en Configuración → Impresiones (bodega o comandas de cocina).",
                        "field": "impresora_id",
                    }
                ],
            }
        )

    @classmethod
    @atomic_tenant
    def ejecutar(cls, user, documento_id: int) -> dict[str, Any]:
        cls._validate_permissions(user)

        try:
            documento = (
                Documento.objects.select_related(
                    "tipo_de_documento",
                    "tercero",
                    "vendedor",
                    "mesa",
                    "mesa__seccion_bodega",
                    "mesa__seccion_bodega__bodega",
                )
                .select_for_update(of=("self",))
                .get(pk=documento_id)
            )
        except Documento.DoesNotExist as exc:
            raise DocumentoComandaNotFoundError() from exc

        if not documento.documentos_items.exists():
            raise DocumentoComandaValidacionError(
                detail={
                    "message": "El documento no tiene ítems para imprimir la precuenta",
                    "errors": [
                        {
                            "code": "POS_PRECuenta_002",
                            "message": "Agregue productos al pedido antes de imprimir.",
                            "field": "documento",
                        }
                    ],
                }
            )

        bodega_id = resolver_bodega_id_desde_documento(documento)
        printer_id, printer_name = cls._resolver_impresora(bodega_id)
        payload = PosDocumentoService._build_precuenta_payload(documento, user)
        ticket = build_escpos_precuenta_bytes(payload)

        try:
            job_id = send_pos_raw_ticket(
                user,
                printer_id,
                ticket,
                title="Precuenta POS",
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

        PosDocumentoService._marcar_precuenta_impresa(documento, user)

        return {
            "printer_id": printer_id,
            "nombre_impresora": printer_name,
            "printnode_job_id": job_id,
        }
