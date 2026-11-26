"""
Pedidos QR públicos — reutiliza Documento / DocumentoItem vía PosItemDocumentoService.
"""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from typing import Any

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from ewoa.common.utils.periodo_utils import periodo_esta_abierto
from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.inventory.errors.errores_documento import DocumentoInvalidDataError
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoEdicionChoices,
    OrigenChoices,
)
from ewoa.inventory.models.productos import Producto, ProductoPrecio
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.services.item_documento_services import PosItemDocumentoService
from ewoa.pos.utils.fecha_operativa import obtener_fecha_operativa_pos
from ewoa.pos_qr.errors.errores_qr_order import (
    QrOrderAlreadyPaidError,
    QrOrderConfigError,
    QrOrderDuplicateError,
    QrOrderPaymentInProgressError,
    QrOrderProductError,
    QrOrderUnavailableError,
    QrOrderValidationError,
    detalle_local_no_recibe_pedidos_qr,
)
from ewoa.pos_qr.services.qr_actor import get_qr_service_user
from ewoa.pos_qr.services.qr_settings import (
    assert_pasarela_lista_si_pago_obligatorio,
    is_qr_pago_obligatorio,
)
from ewoa.pos_qr.services.qr_token_resolver import QrSessionContext, QrTokenResolver

IDEMPOTENCY_TTL_SECONDS = 120
CACHE_KEY_PREFIX = "qr_order_idem:"


class QrOrderService:
    @staticmethod
    def _ensure_local_acepta_pedidos_qr(bodega_id: int, actor) -> PosControlDiario:
        """
        Valida turno POS y período contable antes de tocar documentos.
        Mensajes orientados al comensal (no «aperturar día»).
        """
        control = (
            PosControlDiario.objects.filter(
                bodega_id=bodega_id,
                esta_aperturado=True,
            )
            .order_by("-fecha")
            .first()
        )
        if not control:
            raise QrOrderUnavailableError(detail=detalle_local_no_recibe_pedidos_qr())

        fecha_operativa = obtener_fecha_operativa_pos(user=actor, bodega_id=bodega_id)
        if not periodo_esta_abierto(
            fecha_operativa.year, fecha_operativa.month
        ) or not periodo_esta_abierto(control.fecha.year, control.fecha.month):
            raise QrOrderUnavailableError(detail=detalle_local_no_recibe_pedidos_qr())
        return control

    @staticmethod
    def _map_documento_error_para_comensal(
        exc: DocumentoInvalidDataError,
    ) -> QrOrderError:
        """Evita exponer códigos POS (CONDIA_007) al cliente del QR."""
        detail = getattr(exc, "detail", None) or {}
        errors = detail.get("errors") if isinstance(detail, dict) else []
        first = errors[0] if isinstance(errors, list) and errors else {}
        code = first.get("code") if isinstance(first, dict) else None
        if code == "CONDIA_007":
            return QrOrderUnavailableError(detail=detalle_local_no_recibe_pedidos_qr())
        mensaje_api = detail.get("message") if isinstance(detail, dict) else None
        return QrOrderValidationError(
            detail={
                "message": mensaje_api or "No se pudo registrar el pedido",
                "errors": [
                    {
                        "code": "QRORD_002",
                        "message": (
                            first.get("message")
                            if isinstance(first, dict)
                            else "Revise los productos del carrito"
                        ),
                        "solution": "Solicite ayuda a su mesero si el problema continúa",
                        "field": (
                            first.get("field", "pedido")
                            if isinstance(first, dict)
                            else "pedido"
                        ),
                    }
                ],
            }
        )

    @staticmethod
    def _idempotency_key(token: str, items: list[dict]) -> str:
        normalized = json.dumps(
            sorted(
                [
                    {
                        "producto": i.get("producto"),
                        "cantidad": str(i.get("cantidad")),
                        "notas": (i.get("notas") or i.get("observacion") or "").strip(),
                    }
                    for i in items
                ],
                key=lambda x: (x["producto"], x["cantidad"], x["notas"]),
            ),
            sort_keys=True,
        )
        digest = hashlib.sha256(f"{token}:{normalized}".encode()).hexdigest()
        return f"{CACHE_KEY_PREFIX}{digest}"

    @staticmethod
    def _check_idempotency(key: str) -> dict | None:
        return cache.get(key)

    @staticmethod
    def _store_idempotency(key: str, result: dict) -> None:
        cache.set(key, result, IDEMPOTENCY_TTL_SECONDS)

    @staticmethod
    def _validate_items_payload(items: Any) -> list[dict]:
        if not isinstance(items, list) or len(items) == 0:
            raise QrOrderValidationError(
                detail={
                    "message": "El pedido debe incluir al menos un producto",
                    "errors": [
                        {
                            "code": "QRORD_002",
                            "message": "Lista de ítems vacía",
                            "solution": "Agregue productos al carrito",
                            "field": "items",
                        }
                    ],
                }
            )
        return items

    @staticmethod
    def _resolve_precio_producto(producto_id: int) -> Decimal:
        precio = (
            ProductoPrecio.objects.filter(producto_id=producto_id)
            .order_by("numero_precio")
            .values_list("precio", flat=True)
            .first()
        )
        if precio is None:
            return Decimal("0")
        return Decimal(str(precio))

    @classmethod
    def _validate_producto_line(
        cls, line: dict
    ) -> tuple[int, Decimal, Decimal, str | None]:
        try:
            producto_id = int(line.get("producto"))
            cantidad = Decimal(str(line.get("cantidad")))
        except (TypeError, ValueError) as exc:
            raise QrOrderValidationError(
                detail={
                    "message": "Ítem inválido",
                    "errors": [
                        {
                            "code": "QRORD_002",
                            "message": "producto y cantidad son obligatorios",
                            "field": "items",
                        }
                    ],
                }
            ) from exc

        if cantidad <= 0:
            raise QrOrderValidationError(
                detail={
                    "message": "Cantidad inválida",
                    "errors": [
                        {
                            "code": "QRORD_002",
                            "message": "La cantidad debe ser mayor a cero",
                            "field": "cantidad",
                        }
                    ],
                }
            )

        producto = Producto.objects.filter(pk=producto_id).first()
        if not producto or not producto.activo or not producto.usar_en_facturacion:
            raise QrOrderProductError(
                detail={
                    "message": "Producto agotado",
                    "errors": [
                        {
                            "code": "QRORD_004",
                            "message": (
                                f"{producto.descripcion if producto else producto_id} "
                                "no está disponible en el menú"
                            ),
                            "field": "producto",
                        }
                    ],
                }
            )

        precio = cls._resolve_precio_producto(producto_id)
        notas = line.get("notas") or line.get("observacion")
        notas_str = str(notas).strip() if notas else None
        return producto_id, cantidad, precio, notas_str

    @staticmethod
    def _find_open_documento_for_mesa(mesa_id: int, fecha_cierre) -> Documento | None:
        filtro_fecha = PosItemDocumentoService._q_documento_abierto_fecha_operativa(
            fecha_cierre
        )
        return (
            Documento.objects.filter(
                filtro_fecha,
                mesa_id=mesa_id,
                estado_edicion=EstadoEdicionChoices.EN_EDICION,
                anulado=False,
            )
            .order_by("-id")
            .first()
        )

    @classmethod
    def _mark_documento_qr_pending(cls, documento: Documento) -> None:
        documento.origen = OrigenChoices.QR
        documento.qr_pending_review = True
        documento.qr_awaiting_payment = False
        documento.qr_last_order_at = timezone.now()
        documento.save(
            update_fields=[
                "origen",
                "qr_pending_review",
                "qr_awaiting_payment",
                "qr_last_order_at",
            ]
        )

    @classmethod
    def _mark_documento_qr_awaiting_payment(cls, documento: Documento) -> None:
        """HU-01: pedido creado desde QR; no visible en Touch hasta pago."""
        documento.origen = OrigenChoices.QR
        documento.qr_pending_review = False
        documento.qr_awaiting_payment = True
        documento.qr_last_order_at = timezone.now()
        documento.save(
            update_fields=[
                "origen",
                "qr_pending_review",
                "qr_awaiting_payment",
                "qr_last_order_at",
            ]
        )

    @classmethod
    def create_order(cls, token: str, data: dict[str, Any]) -> dict[str, Any]:
        ctx = QrTokenResolver.resolve(token, bind_tenant=True, public=True)
        items = cls._validate_items_payload(data.get("items"))

        idem_key = data.get("idempotency_key") or cls._idempotency_key(token, items)
        cached = cls._check_idempotency(idem_key)
        if cached:
            return cached

        if not ctx.tipo_documento_id:
            raise QrOrderConfigError(
                detail={
                    "message": "POS no configurado para pedidos QR",
                    "errors": [
                        {
                            "code": "QRORD_010",
                            "message": "Falta tipo de documento para pedidos QR",
                            "solution": (
                                "En Configuración general → POS defina el tipo de documento "
                                "(pos_tipo_documento), o asígnelo en la configuración POS de la bodega"
                            ),
                            "field": "tipo_documento",
                        }
                    ],
                }
            )

        try:
            actor = get_qr_service_user(empresa_id=ctx.empresa_id)
        except QrOrderConfigError as exc:
            raise exc

        # Misma bodega del token → fecha operativa y documentos abiertos alineados con el POS.
        if getattr(actor, "bodega_id", None) != ctx.bodega_id:
            actor.bodega_id = ctx.bodega_id

        control = cls._ensure_local_acepta_pedidos_qr(ctx.bodega_id, actor)

        validated_lines: list[tuple[int, Decimal, Decimal, str | None]] = []
        for line in items:
            validated_lines.append(cls._validate_producto_line(line))

        db_alias = resolve_tenant_db_alias()
        pago_obligatorio = is_qr_pago_obligatorio()
        if pago_obligatorio:
            assert_pasarela_lista_si_pago_obligatorio()

        documento_id: int | None = None
        documento: Documento | None = None

        with transaction.atomic(using=db_alias):
            filtro_fecha = PosItemDocumentoService._q_documento_abierto_fecha_operativa(
                control.fecha
            )
            locked = (
                Documento.objects.using(db_alias)
                .select_for_update()
                .filter(
                    filtro_fecha,
                    mesa_id=ctx.mesa_id,
                    estado_edicion=EstadoEdicionChoices.EN_EDICION,
                    anulado=False,
                )
                .order_by("-id")
                .first()
            )

            if locked and locked.qr_awaiting_payment:
                raise QrOrderPaymentInProgressError()

            if locked and locked.qr_pagado and not locked.qr_awaiting_payment:
                raise QrOrderAlreadyPaidError()

            for producto_id, cantidad, precio, notas in validated_lines:
                payload: dict[str, Any] = {
                    "producto": producto_id,
                    "cantidad": str(cantidad),
                    "precio": str(precio),
                    "observacion": notas,
                    "info_electronica": {"tipo_operacion_dian": 5},
                }
                if locked:
                    payload["documento"] = locked.id
                else:
                    payload["mesa"] = ctx.mesa_id
                    payload["tipo_documento"] = ctx.tipo_documento_id
                    if ctx.vendedor_id:
                        payload["vendedor"] = ctx.vendedor_id

                try:
                    result = PosItemDocumentoService.create_item_documento(
                        actor, payload
                    )
                except DocumentoInvalidDataError as exc:
                    raise cls._map_documento_error_para_comensal(exc) from exc
                doc_data = result.get("data") or {}
                documento_id = doc_data.get("id")
                if documento_id:
                    locked = (
                        Documento.objects.using(db_alias)
                        .select_for_update()
                        .get(pk=documento_id)
                    )
                elif locked is None:
                    raise QrOrderValidationError(
                        detail={
                            "message": "No se pudo registrar el pedido",
                            "errors": [
                                {
                                    "code": "QRORD_002",
                                    "message": "No se obtuvo el documento del pedido",
                                    "field": "documento",
                                }
                            ],
                        }
                    )

            if not locked and documento_id:
                locked = Documento.objects.using(db_alias).get(pk=documento_id)

            if not locked:
                raise QrOrderValidationError(
                    detail={
                        "message": "No se pudo crear el documento",
                        "errors": [
                            {
                                "code": "QRORD_002",
                                "message": "Error interno al registrar pedido",
                                "field": "documento",
                            }
                        ],
                    }
                )

            if pago_obligatorio:
                cls._mark_documento_qr_awaiting_payment(locked)
            else:
                cls._mark_documento_qr_pending(locked)
            documento = locked

        if not pago_obligatorio:
            from ewoa.core.services.notification_service import (
                enviar_qr_new_order_empresa,
                enviar_qr_table_updated_empresa,
            )

            enviar_qr_new_order_empresa(
                ctx.empresa_id,
                documento_id=documento.id,
                mesa_id=ctx.mesa_id,
                mesa_nombre=ctx.mesa.descripcion,
                pending_review=True,
                items_count=len(validated_lines),
            )
            enviar_qr_table_updated_empresa(
                ctx.empresa_id,
                mesa_id=ctx.mesa_id,
                mesa_nombre=ctx.mesa.descripcion,
                documento_id=documento.id,
                pending_review=True,
            )
            response = {
                "message": "Pedido registrado. El local lo revisará en breve.",
                "data": {
                    "documento_id": documento.id,
                    "mesa_nombre": ctx.mesa.descripcion,
                    "items_count": len(validated_lines),
                    "pending_review": True,
                    "awaiting_payment": False,
                    "pago_obligatorio": False,
                },
            }
        else:
            response = {
                "message": "Pedido registrado. Complete el pago para enviarlo al local.",
                "data": {
                    "documento_id": documento.id,
                    "mesa_nombre": ctx.mesa.descripcion,
                    "items_count": len(validated_lines),
                    "pending_review": False,
                    "awaiting_payment": True,
                    "pago_obligatorio": True,
                },
            }
        cls._store_idempotency(idem_key, response)
        return response
