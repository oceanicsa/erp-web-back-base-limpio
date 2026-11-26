"""
Menú público tienda virtual / catálogo.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from ewoa.facturacion_qr.constants import ModoPublicacionChoices
from ewoa.facturacion_qr.models import (
    FacturacionQrConfig,
    FacturacionQrProductoPublicado,
)
from ewoa.facturacion_qr.services.facturacion_qr_config_service import (
    FacturacionQrConfigService,
)
from ewoa.facturacion_qr.services.facturacion_qr_token_resolver import (
    FacturacionQrSessionContext,
)
from ewoa.inventory.models.productos import ProductoPrecio
from ewoa.pos.services.grupos_productos_services import GruposProductosService
from ewoa.pos_qr.errors.errores_qr_order import QrOrderConfigError
from ewoa.pos_qr.services.qr_actor import get_qr_service_user
class FacturacionQrPublicMenuService:
    @staticmethod
    def _productos_permitidos(config: FacturacionQrConfig) -> set[int] | None:
        if config.todos_los_productos:
            return None
        return set(
            FacturacionQrProductoPublicado.objects.filter(config=config).values_list(
                "producto_id", flat=True
            )
        )

    @staticmethod
    def _filtrar_producto(item: dict[str, Any], permitidos: set[int] | None) -> bool:
        pid = item.get("id")
        if not pid or not item.get("activo", True):
            return False
        if permitidos is None:
            return True
        return int(pid) in permitidos

    @staticmethod
    def _precio_activo_publico(producto_id: int | None) -> float:
        if not producto_id:
            return 0.0
        precio_row = (
            ProductoPrecio.objects.filter(producto_id=int(producto_id), activo=True)
            .order_by("numero_precio", "id")
            .first()
        )
        if not precio_row:
            return 0.0
        valor = Decimal(str(precio_row.precio or 0))
        return float(valor) if valor > 0 else 0.0

    @staticmethod
    def _enrich_producto(item: dict[str, Any]) -> dict[str, Any]:
        detalles = item.get("detalles")
        if detalles is not None and str(detalles).strip().lower() in (
            "sin detalle",
            "",
        ):
            detalles = None
        precio = FacturacionQrPublicMenuService._precio_activo_publico(item.get("id"))
        activo_producto = bool(item.get("activo", True))
        return {
            "id": item.get("id"),
            "nombre": item.get("descripcion") or item.get("codigo"),
            "descripcion": item.get("descripcion"),
            "detalles": detalles,
            "codigo": item.get("codigo"),
            "precio": precio,
            "imagen_url": item.get("foto_url"),
            "disponible": activo_producto and precio > 0,
            "unidad_medida": item.get("unidad_medida"),
        }

    @classmethod
    def build_session_payload(cls, ctx: FacturacionQrSessionContext) -> dict[str, Any]:
        config = FacturacionQrConfigService.get_or_create_config()
        titulo_ui = (
            "Catálogo virtual"
            if ctx.modo == ModoPublicacionChoices.CATALOGO
            else "Tienda virtual"
        )
        return {
            "valid": True,
            "token": ctx.token,
            "modo": ctx.modo,
            "titulo_ui": titulo_ui,
            "carrito_habilitado": ctx.pedidos_habilitados,
            "pago_habilitado": ctx.pago_habilitado,
            "empresa": {
                "subdominio": (
                    ctx.empresa.suscriptor.subdominio
                    if ctx.empresa.suscriptor_id
                    else ""
                ),
                "nombre": ctx.empresa.razon_social,
            },
            "config": FacturacionQrConfigService.checkout_config_publica(config),
        }

    @classmethod
    def build_menu_payload(cls, ctx: FacturacionQrSessionContext) -> dict[str, Any]:
        config = FacturacionQrConfigService.get_or_create_config()
        permitidos = cls._productos_permitidos(config)
        try:
            actor = get_qr_service_user(empresa_id=ctx.empresa_id)
        except QrOrderConfigError:
            actor = None
        if actor is not None:
            actor.bodega_id = ctx.bodega_id

        catalog = GruposProductosService.get_grupos_con_productos(
            actor,
            limite_por_grupo=None,
            solo_productos_activos=True,
            tipo_documento_id=config.tipo_documento_id,
            bodega_id=ctx.bodega_id,
            solo_grupos_habilitados_facturacion=True,
        )
        grupos_out = []
        for g in catalog.get("grupos", []):
            productos = [
                cls._enrich_producto(p)
                for p in g.get("productos", [])
                if cls._filtrar_producto(p, permitidos)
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
            if cls._filtrar_producto(p, permitidos)
        ]
        session = cls.build_session_payload(ctx)
        return {
            **session,
            "grupos": grupos_out,
            "top_ventas": top_ventas,
        }
