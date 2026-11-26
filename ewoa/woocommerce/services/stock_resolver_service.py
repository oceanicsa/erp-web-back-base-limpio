"""
Cálculo de existencias para WooCommerce desde ``ine_saldo_producto``.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Dict, Iterable, List

from django.db.models import Max, Sum
from django.db.models.functions import Coalesce

from ewoa.inventory.models.documentos import SaldoProducto
from ewoa.inventory.models.productos import Producto
from ewoa.woocommerce.services.wc_config_service import WooCommerceConfigService


class StockResolverService:
    """
    Suma saldos del último período por producto (todas o bodegas configuradas).
    """

    @classmethod
    def resolve_for_productos(cls, productos: Iterable[Producto]) -> Dict[str, float]:
        codigos = [p.codigo for p in productos]
        if not codigos:
            return {}

        producto_ids = list(
            Producto.objects.filter(codigo__in=codigos).values_list("id", flat=True)
        )
        if not producto_ids:
            return {}

        latest = SaldoProducto.objects.filter(producto_id__in=producto_ids).aggregate(
            max_anio=Max("anio"),
            max_mes=Max("mes"),
        )
        max_anio, max_mes = latest.get("max_anio"), latest.get("max_mes")
        if max_anio is None or max_mes is None:
            return dict.fromkeys(codigos, 0.0)

        qs = SaldoProducto.objects.filter(
            producto_id__in=producto_ids,
            anio=max_anio,
            mes=max_mes,
        )
        bodega_ids = WooCommerceConfigService.bodega_ids_para_stock()
        if bodega_ids:
            qs = qs.filter(bodega_id__in=bodega_ids)

        aggregated = qs.values("producto__codigo").annotate(
            total=Coalesce(Sum("saldo_total"), Decimal("0"))
        )
        result = {
            row["producto__codigo"]: float(row["total"] or 0) for row in aggregated
        }
        for codigo in codigos:
            result.setdefault(codigo, 0.0)
        return result
