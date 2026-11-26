"""Selector de productos ERP candidatos a sincronizar con WooCommerce."""

from __future__ import annotations

from typing import Any, Dict, Optional

from django.db.models import Q, QuerySet

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.models.grupo import EcommerceMostrarChoices
from ewoa.inventory.models.productos import Producto
from ewoa.woocommerce.constants import WC_FILTRAR_SOLO_CON_REFERENCIA


class ProductFilterService:
    """Equivalente a ``FiltradorDeProductos`` (oceanicipc)."""

    def __init__(self, filtros: Optional[Dict[str, Any]] = None) -> None:
        self.filtros = filtros or {}

    def get_queryset(self) -> QuerySet[Producto]:
        qs = (
            Producto.objects.filter(activo=True)
            .filter(
                ecommerce_mostrar__in=[
                    EcommerceMostrarChoices.PUBLICAR,
                    EcommerceMostrarChoices.BORRADOR,
                ]
            )
            .select_related("grupo", "subgrupo", "tarifa_iva")
            .order_by("codigo")
        )

        grupos = self.filtros.get("grupos")
        if grupos:
            qs = qs.filter(grupo_id__in=grupos)

        subgrupos = self.filtros.get("subgrupos")
        if subgrupos:
            qs = qs.filter(subgrupo_id__in=subgrupos)

        referencias = self.filtros.get("referencias")
        if referencias:
            qs = qs.filter(referencia__in=referencias)

        codigos = self.filtros.get("codigos")
        if codigos:
            qs = qs.filter(codigo__in=codigos)

        producto_ids = self.filtros.get("producto_ids")
        if producto_ids:
            qs = qs.filter(id__in=producto_ids)

        if ConfiguracionGeneral.get_bool(WC_FILTRAR_SOLO_CON_REFERENCIA, default=False):
            qs = qs.exclude(Q(referencia__isnull=True) | Q(referencia=""))

        return qs
