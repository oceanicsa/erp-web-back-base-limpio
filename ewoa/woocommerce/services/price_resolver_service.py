"""Resolución de precio de venta para WooCommerce."""

from __future__ import annotations

from decimal import Decimal

from ewoa.inventory.models.productos import Producto, ProductoPrecio
from ewoa.woocommerce.services.wc_config_service import WooCommerceConfigService


class PriceResolverService:
    @classmethod
    def regular_price(cls, producto: Producto) -> str:
        numero = WooCommerceConfigService.precio_numero()
        try:
            pp = ProductoPrecio.objects.get(
                producto=producto,
                numero_precio=numero,
                activo=True,
            )
            return str(pp.precio)
        except ProductoPrecio.DoesNotExist:
            fallback = producto.costo_ultimo or Decimal("0")
            return str(fallback)
