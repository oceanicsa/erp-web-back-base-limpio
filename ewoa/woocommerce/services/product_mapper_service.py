"""Mapeo Producto ERP → payload REST WooCommerce."""

from __future__ import annotations

from typing import Any, Dict

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.models.grupo import EcommerceMostrarChoices
from ewoa.inventory.models.productos import Producto
from ewoa.woocommerce.constants import (
    MAPEO_NO_DEFINIDO,
    MAPEO_REFERENCIA,
    WC_MAPEO_DESCRIPCION,
    WC_MAPEO_DESCRIPCION_CORTA,
)
from ewoa.woocommerce.services.price_resolver_service import PriceResolverService
from ewoa.woocommerce.services.wc_config_service import WooCommerceConfigService


class ProductMapperService:
    def __init__(self, stocks: Dict[str, float]) -> None:
        self.stocks = stocks
        self.registrar_categorias = (
            WooCommerceConfigService.registrar_categorias_grupos()
        )
        self.mapeo_desc = (
            ConfiguracionGeneral.get_int(
                WC_MAPEO_DESCRIPCION, default=MAPEO_NO_DEFINIDO
            )
            or MAPEO_NO_DEFINIDO
        )
        self.mapeo_desc_corta = (
            ConfiguracionGeneral.get_int(
                WC_MAPEO_DESCRIPCION_CORTA, default=MAPEO_NO_DEFINIDO
            )
            or MAPEO_NO_DEFINIDO
        )

    def to_woocommerce(self, producto: Producto) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "name": (
                producto.descripcion
                if producto.activo
                else f"(inactivo) {producto.descripcion}"
            ),
            "sku": producto.codigo,
            "regular_price": PriceResolverService.regular_price(producto),
            "tax_status": "taxable",
            "weight": str(producto.peso_kg or 0),
            "manage_stock": bool(producto.maneja_existencias),
            "stock_quantity": self.stocks.get(producto.codigo, 0.0),
            "status": self._wc_status(producto),
        }
        self._apply_description(producto, payload, self.mapeo_desc, "description")
        self._apply_description(
            producto, payload, self.mapeo_desc_corta, "short_description"
        )
        if (
            self.registrar_categorias
            and producto.grupo_id
            and producto.grupo.ecommerce_id
        ):
            payload["categories"] = [{"id": producto.grupo.ecommerce_id}]
        if producto.tarifa_iva_id and producto.tarifa_iva:
            porcentaje = int(float(producto.tarifa_iva.porcentaje or 0))
            tax_class = ConfiguracionGeneral.get_text(
                f"wc_iva_{porcentaje}", default=""
            )
            if tax_class:
                payload["tax_class"] = tax_class.strip().lower().replace(" ", "-")
        return payload

    @staticmethod
    def _wc_status(producto: Producto) -> str:
        if not producto.activo:
            return "draft"
        if producto.ecommerce_mostrar == EcommerceMostrarChoices.PUBLICAR:
            return "publish"
        if producto.ecommerce_mostrar == EcommerceMostrarChoices.BORRADOR:
            return "draft"
        return "draft"

    def _apply_description(
        self,
        producto: Producto,
        payload: Dict[str, Any],
        mapeo: int,
        wc_field: str,
    ) -> None:
        if mapeo == MAPEO_NO_DEFINIDO:
            return
        if mapeo == MAPEO_REFERENCIA and producto.referencia:
            payload[wc_field] = producto.referencia
