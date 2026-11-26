"""Queryset y filtros de exportación (Excel/PDF) — cierres contables."""

from __future__ import annotations

from typing import Any

from django.db.models import Subquery

from ewoa.contabilidad.models.cierre_contable import CierreContable
from ewoa.core.utils.exporter_excel_pdf import _resolver_filtros_y_order_export


def _parse_cuentas_contables_cerrar(request) -> list[int]:
    raw = request.query_params.get("cuentas_contables_cerrar")
    if not raw:
        return []

    ids: list[int] = []
    for parte in str(raw).split(","):
        parte = parte.strip()
        if not parte:
            continue
        ids.append(int(parte))
    return ids


def resolver_filtros_export_cierre_contable(
    request,
    *,
    order_by: str = "descripcion",
) -> tuple[dict[str, Any], str]:
    """
    Filtros de exportación desde query params.

    Soporta campos del modelo vía ``_resolver_filtros_y_order_export`` y el
    parámetro ``cuentas_contables_cerrar`` (IDs separados por coma) sobre la
    relación ``cuentas_cerrar``.
    """
    filtros, order_by_resuelto = _resolver_filtros_y_order_export(
        request, CierreContable, order_by
    )
    cuentas_ids = _parse_cuentas_contables_cerrar(request)
    if cuentas_ids:
        subquery = CierreContable.objects.filter(
            cuentas_cerrar__cuenta_contable_cerrar_id__in=cuentas_ids
        ).values("pk")
        filtros["pk__in"] = Subquery(subquery)
    return filtros, order_by_resuelto


def queryset_cierre_contable_export_desde_request(
    request,
    *,
    order_by: str = "descripcion",
):
    filtros, order_by_resuelto = resolver_filtros_export_cierre_contable(
        request, order_by=order_by
    )
    return CierreContable.objects.filter(**filtros).order_by(order_by_resuelto)
