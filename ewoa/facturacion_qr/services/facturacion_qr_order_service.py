"""
Pedidos tienda virtual — PosItemDocumentoService + DocumentoService.
"""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from typing import Any

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.facturacion_qr.constants import ModoPublicacionChoices
from ewoa.facturacion_qr.errors.errores_facturacion_qr import (
    FacturacionQrValidationError,
)
from ewoa.facturacion_qr.services.facturacion_qr_config_service import (
    FacturacionQrConfigService,
)
from ewoa.facturacion_qr.services.facturacion_qr_token_resolver import (
    FacturacionQrTokenResolver,
)
from ewoa.inventory.errors.errores_documento import DocumentoInvalidDataError
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.models.productos import Producto, ProductoPrecio
from ewoa.pos.services.item_documento_services import PosItemDocumentoService
from ewoa.pos_qr.errors.errores_qr_order import (
    QrOrderDuplicateError,
    QrOrderPaymentInProgressError,
    QrOrderProductError,
    QrOrderValidationError,
)
from ewoa.pos_qr.services.qr_actor import get_qr_service_user
from ewoa.pos_qr.services.qr_settings import assert_pasarela_lista_si_pago_obligatorio

IDEMPOTENCY_TTL_SECONDS = 120
CACHE_KEY_PREFIX = "fqr_order_idem:"


class FacturacionQrOrderService:
    @staticmethod
    def _idempotency_key(empresa_id: int, token: str, items: list) -> str:
        raw = json.dumps(
            {"empresa_id": int(empresa_id), "token": token, "items": items},
            sort_keys=True,
        )
        return hashlib.sha256(raw.encode()).hexdigest()

    @classmethod
    def _cache_key(cls, empresa_id: int, idem_key: str) -> str:
        return f"{CACHE_KEY_PREFIX}{int(empresa_id)}:{idem_key}"

    @classmethod
    def _check_idempotency(cls, empresa_id: int, key: str) -> dict | None:
        cached = cache.get(cls._cache_key(empresa_id, key))
        return cached if isinstance(cached, dict) else None

    @classmethod
    def _store_idempotency(cls, empresa_id: int, key: str, response: dict) -> None:
        cache.set(
            cls._cache_key(empresa_id, key),
            response,
            IDEMPOTENCY_TTL_SECONDS,
        )

    @classmethod
    def _validate_items_payload(cls, raw_items) -> list[dict]:
        if not isinstance(raw_items, list) or not raw_items:
            raise QrOrderValidationError(
                detail={
                    "message": "Carrito vacío",
                    "errors": [
                        {
                            "code": "FQR_002",
                            "message": "Agregue productos al carrito",
                            "field": "items",
                        }
                    ],
                }
            )
        return raw_items

    @classmethod
    def _producto_publicado(cls, producto_id: int) -> bool:
        config = FacturacionQrConfigService.get_or_create_config()
        if config.todos_los_productos:
            return True
        from ewoa.facturacion_qr.models import FacturacionQrProductoPublicado

        return FacturacionQrProductoPublicado.objects.filter(
            config=config, producto_id=producto_id
        ).exists()

    @classmethod
    def _validate_producto_line(
        cls, line: dict
    ) -> tuple[int, Decimal, Decimal, str | None]:
        producto_id = int(line.get("producto_id") or line.get("producto") or 0)
        if producto_id <= 0:
            raise QrOrderProductError()
        if not cls._producto_publicado(producto_id):
            raise QrOrderProductError()
        from ewoa.inventory.utils.producto_usar_en_facturacion import (
            producto_habilitado_para_tienda_virtual,
        )

        producto = (
            Producto.objects.filter(pk=producto_id).select_related("grupo").first()
        )
        if not producto or not producto_habilitado_para_tienda_virtual(producto):
            raise QrOrderProductError()
        cantidad = Decimal(str(line.get("cantidad") or 1))
        if cantidad <= 0:
            raise QrOrderValidationError()
        precio_row = (
            ProductoPrecio.objects.filter(producto_id=producto_id, activo=True)
            .order_by("numero_precio", "id")
            .first()
        )
        if not precio_row or Decimal(str(precio_row.precio or 0)) <= 0:
            raise QrOrderProductError()
        precio = Decimal(str(precio_row.precio))
        notas = line.get("notas") or line.get("observacion")
        notas_str = str(notas).strip() if notas else None
        return producto_id, cantidad, precio, notas_str

    @classmethod
    def _mark_awaiting_payment(cls, documento: Documento) -> None:
        documento.qr_pending_review = False
        documento.qr_awaiting_payment = True
        documento.qr_last_order_at = timezone.now()
        documento.save(
            update_fields=[
                "qr_pending_review",
                "qr_awaiting_payment",
                "qr_last_order_at",
            ]
        )

    @classmethod
    def create_order(cls, token: str, data: dict[str, Any]) -> dict[str, Any]:
        # pylint: disable=too-many-locals,too-many-branches
        ctx = FacturacionQrTokenResolver.resolve(token, bind_tenant=True, public=True)
        if ctx.modo != ModoPublicacionChoices.TIENDA:
            raise FacturacionQrValidationError(
                detail={
                    "message": "Solo consulta",
                    "errors": [
                        {
                            "code": "FQR_004",
                            "message": "Esta publicación no permite pedidos",
                            "field": "modo",
                        }
                    ],
                }
            )

        items = cls._validate_items_payload(data.get("items"))
        idem_key = cls._idempotency_key(ctx.empresa_id, token, items)
        cached = cls._check_idempotency(ctx.empresa_id, idem_key)
        if cached:
            return cached
        lock_key = f"{cls._cache_key(ctx.empresa_id, idem_key)}:lock"
        lock_acquired = cache.add(lock_key, 1, IDEMPOTENCY_TTL_SECONDS)
        if not lock_acquired:
            cached = cls._check_idempotency(ctx.empresa_id, idem_key)
            if cached:
                return cached
            raise QrOrderDuplicateError(
                detail={
                    "message": "Pedido en proceso",
                    "errors": [
                        {
                            "code": "QRORD_003",
                            "message": (
                                "Ya hay una solicitud registrando este pedido. "
                                "Espere un momento e intente de nuevo."
                            ),
                            "field": "items",
                        }
                    ],
                }
            )

        try:
            assert_pasarela_lista_si_pago_obligatorio()
            actor = get_qr_service_user(empresa_id=ctx.empresa_id)
            actor.bodega_id = ctx.bodega_id

            validated_lines = [cls._validate_producto_line(line) for line in items]
            documento_id: int | None = None
            db_alias = resolve_tenant_db_alias()

            with transaction.atomic(using=db_alias):
                for producto_id, cantidad, precio, notas in validated_lines:
                    if documento_id:
                        payload = {
                            "documento": documento_id,
                            "bodega": ctx.bodega_id,
                            "producto": producto_id,
                            "cantidad": str(cantidad),
                            "precio": str(precio),
                            "observacion": notas,
                        }
                    else:
                        payload = {
                            "facturacion_qr_token": token,
                            "bodega": ctx.bodega_id,
                            "tipo_documento": ctx.tipo_documento_id,
                            "producto": producto_id,
                            "cantidad": str(cantidad),
                            "precio": str(precio),
                            "observacion": notas,
                            "info_electronica": {"tipo_operacion_dian": 5},
                        }
                    if ctx.vendedor_id and not documento_id:
                        payload["vendedor"] = ctx.vendedor_id
                    tercero_id = data.get("tercero_id")
                    if tercero_id and not documento_id:
                        payload["tercero"] = int(tercero_id)
                    try:
                        result = PosItemDocumentoService.create_item_documento(
                            actor, payload
                        )
                    except DocumentoInvalidDataError as exc:
                        raise QrOrderValidationError(
                            detail=getattr(exc, "detail", None) or {"message": str(exc)}
                        ) from exc
                    doc_data = result.get("data") or {}
                    if not documento_id:
                        documento_id = doc_data.get("id")

                if not documento_id:
                    raise QrOrderValidationError()

                documento = (
                    Documento.objects.using(db_alias)
                    .select_for_update()
                    .get(pk=documento_id)
                )
                if documento.qr_awaiting_payment or documento.qr_pagado:
                    raise QrOrderPaymentInProgressError()
                cls._mark_awaiting_payment(documento)

            response = {
                "message": "Pedido registrado. Continúe al pago.",
                "data": {
                    "documento_id": documento.id,
                    "items_count": len(validated_lines),
                    "awaiting_payment": True,
                    "pago_obligatorio": True,
                },
            }
            cls._store_idempotency(ctx.empresa_id, idem_key, response)
            return response
        finally:
            if lock_acquired:
                cache.delete(lock_key)
