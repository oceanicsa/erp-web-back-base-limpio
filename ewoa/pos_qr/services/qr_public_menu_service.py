"""
Menú público QR — reutiliza catálogo POS; solo productos activos.
"""

from __future__ import annotations

from typing import Any

from ewoa.pos.services.grupos_productos_services import GruposProductosService
from ewoa.pos_qr.errors.errores_qr_order import QrOrderConfigError
from ewoa.pos_qr.services.qr_actor import get_qr_service_user
from ewoa.pos_qr.services.qr_mesa_availability_service import QrMesaAvailabilityService
from ewoa.pos_qr.services.qr_settings import (
    is_pasarela_wompi_lista,
    is_qr_orders_enabled,
    is_qr_pago_obligatorio,
)
from ewoa.pos_qr.services.qr_token_resolver import QrSessionContext


class QrPublicMenuService:
    @staticmethod
    def _assert_mesa_disponible(ctx: QrSessionContext) -> None:
        from ewoa.pos_qr.services.qr_actor import get_qr_service_user

        try:
            actor = get_qr_service_user(empresa_id=ctx.empresa_id)
        except QrOrderConfigError:
            return
        if getattr(actor, "bodega_id", None) != ctx.bodega_id:
            actor.bodega_id = ctx.bodega_id
        QrMesaAvailabilityService.assert_mesa_disponible_para_comensal(
            mesa_id=ctx.mesa_id,
            bodega_id=ctx.bodega_id,
            actor=actor,
        )

    @staticmethod
    def build_session_payload(ctx: QrSessionContext) -> dict[str, Any]:
        QrPublicMenuService._assert_mesa_disponible(ctx)
        seccion = ctx.mesa.seccion_bodega
        bodega = seccion.bodega if seccion else None
        return {
            "valid": True,
            "token": ctx.token,
            "mesa": {
                "nombre": ctx.mesa.descripcion,
                "seccion": seccion.descripcion if seccion else "",
                "ubicacion": seccion.ubicacion if seccion else "",
            },
            "bodega": {
                "nombre": bodega.descripcion if bodega else "",
            },
            "empresa": {
                "subdominio": (
                    ctx.empresa.suscriptor.subdominio
                    if ctx.empresa.suscriptor_id
                    else ""
                ),
                "nombre": ctx.empresa.razon_social,
            },
            "config": {
                "qr_pedidos_habilitados": is_qr_orders_enabled(),
                "qr_pago_obligatorio": is_qr_pago_obligatorio(),
                "qr_pasarela_wompi_lista": is_pasarela_wompi_lista(),
            },
        }

    @staticmethod
    def _enrich_producto(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": item.get("id"),
            "nombre": item.get("descripcion") or item.get("codigo"),
            "descripcion": item.get("descripcion"),
            "detalles": item.get("detalles"),
            "codigo": item.get("codigo"),
            "precio": item.get("precio", 0),
            "imagen_url": item.get("foto_url"),
            # Solo llegan productos activos; se mantiene el flag por compatibilidad front.
            "disponible": True,
            "unidad_medida": item.get("unidad_medida"),
        }

    @classmethod
    def build_menu_payload(cls, ctx: QrSessionContext) -> dict[str, Any]:
        try:
            actor = get_qr_service_user(empresa_id=ctx.empresa_id)
        except QrOrderConfigError:
            actor = None

        catalog = GruposProductosService.get_grupos_con_productos(
            actor,
            limite_por_grupo=None,
            solo_productos_activos=True,
        )

        grupos_out = []
        for g in catalog.get("grupos", []):
            productos = [
                cls._enrich_producto(p)
                for p in g.get("productos", [])
                if p.get("id") and bool(p.get("activo", True))
            ]
            if not productos:
                continue
            grupos_out.append(
                {
                    "id": g.get("id"),
                    "nombre": g.get("descripcion"),
                    "productos": productos,
                }
            )

        top_ventas = [
            cls._enrich_producto(p)
            for p in catalog.get("top_ventas", [])
            if p.get("id") and bool(p.get("activo", True))
        ]

        session = cls.build_session_payload(ctx)
        return {
            **session,
            "grupo_predeterminado": catalog.get("grupo_predeterminado"),
            "grupos": grupos_out,
            "top_ventas": top_ventas,
        }
