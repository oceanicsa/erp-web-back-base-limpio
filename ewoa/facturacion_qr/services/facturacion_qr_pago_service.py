"""
Checkout Wompi tienda virtual (reutiliza QrPagoWompiService).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from ewoa.facturacion_qr.services.facturacion_qr_token_resolver import (
    FacturacionQrTokenResolver,
)
from ewoa.pos_qr.services.qr_pago_wompi_service import QrPagoWompiService


class FacturacionQrPagoService:
    @classmethod
    def iniciar_checkout(
        cls,
        token: str,
        documento_id: int,
        *,
        propina: Decimal | None = None,
    ) -> dict[str, Any]:
        ctx = FacturacionQrTokenResolver.resolve(token, bind_tenant=True, public=True)
        return QrPagoWompiService.iniciar_checkout(
            token,
            documento_id,
            propina=propina,
            mesa_id_override=0,
            mesa_nombre_override=ctx.empresa.razon_social,
        )

    @classmethod
    def consultar_estado(
        cls,
        token: str,
        *,
        referencia: str | None = None,
        documento_id: int | None = None,
        sync_wompi: bool = False,
    ) -> dict[str, Any]:
        FacturacionQrTokenResolver.resolve(token, bind_tenant=True, public=True)
        return QrPagoWompiService.consultar_estado(
            token,
            referencia=referencia,
            documento_id=documento_id,
            sync_wompi=sync_wompi,
            mesa_id_override=0,
        )

    @classmethod
    def consultar_recibo(cls, token: str, documento_id: int) -> dict[str, Any]:
        ctx = FacturacionQrTokenResolver.resolve(token, bind_tenant=True, public=True)
        return QrPagoWompiService.consultar_recibo(
            token,
            documento_id,
            mesa_id_override=0,
            mesa_nombre_override=ctx.empresa.razon_social,
        )

    @classmethod
    def adjuntar_transaccion(
        cls,
        token: str,
        referencia: str,
        wompi_transaction_id: str,
    ) -> dict[str, Any]:
        FacturacionQrTokenResolver.resolve(token, bind_tenant=True, public=True)
        return QrPagoWompiService.adjuntar_transaccion(
            token,
            referencia,
            wompi_transaction_id,
            mesa_id_override=0,
        )
