"""
Registro de pago aprobado Wompi — venta tienda virtual (sin Touch).
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from ewoa.core.middleware import get_current_empresa
from ewoa.core.services.notification_service import enviar_notificacion_empresa
from ewoa.facturacion_qr.services.facturacion_qr_config_service import (
    FacturacionQrConfigService,
)
from ewoa.inventory.models.documentos import Documento, OrigenChoices
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.pos_qr.errors.errores_qr_pago import QrPagoConfigError
from ewoa.pos_qr.models.qr_pago_wompi import QrPagoWompi
from ewoa.pos_qr.services.qr_actor import get_qr_service_user
from ewoa.pos_qr.services.qr_settings import get_forma_pago_qr

EVENTO_VENTA_VIRTUAL = "venta_virtual"


def registrar_pago_tienda_virtual_aprobado(
    documento: Documento, pago: QrPagoWompi
) -> None:
    empresa = get_current_empresa()
    empresa_id = getattr(empresa, "id", None)
    if not empresa_id:
        raise QrPagoConfigError(
            detail={
                "message": "Sin empresa en contexto",
                "errors": [
                    {
                        "code": "QRPAGO_032",
                        "message": "No se pudo registrar el pago en caja",
                        "field": "empresa",
                    }
                ],
            }
        )

    config = FacturacionQrConfigService.get_or_create_config()
    forma = config.forma_pago or get_forma_pago_qr()
    if forma is None:
        raise ValueError("Falta forma de pago tienda virtual")

    user = get_qr_service_user(empresa_id=int(empresa_id))
    propina = Decimal(str(getattr(pago, "propina", 0) or 0))
    doc_total = (documento.tot_gran_total or Decimal("0")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )

    DocumentoService.pagar_documento(
        user,
        documento.id,
        {
            "pagos": [
                {
                    "forma_pago": forma.id,
                    "valor_pago": str(doc_total),
                    "propina": float(propina),
                }
            ]
        },
        request=None,
    )
    documento.refresh_from_db()
    documento.origen = OrigenChoices.TIENDA_VIRTUAL
    documento.qr_pagado = True
    documento.qr_awaiting_payment = False
    documento.qr_pending_review = False
    documento.save(
        update_fields=[
            "origen",
            "qr_pagado",
            "qr_awaiting_payment",
            "qr_pending_review",
        ]
    )

    total = (documento.tot_gran_total or Decimal("0")).quantize(Decimal("1"))
    enviar_notificacion_empresa(
        int(empresa_id),
        titulo="Nueva venta en la tienda virtual",
        mensaje=(
            f"Entró la factura {documento.prefijo}-{documento.numero_documento} "
            f"por ${total:,}".replace(",", ".")
        ),
        nivel="success",
        evento=EVENTO_VENTA_VIRTUAL,
        documento_id=documento.id,
    )
