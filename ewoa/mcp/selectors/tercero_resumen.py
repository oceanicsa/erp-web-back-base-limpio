"""Resumen comercial de un tercero (ventas + cartera)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from django.db.models import Count, Sum
from django.utils import timezone

from ewoa.mcp.selectors import cartera as selector_cxc
from ewoa.mcp.selectors import documentos as selector_documentos


def resumen_tercero(
    tercero_id: int,
    *,
    dias: int = 90,
) -> dict[str, Any]:
    hoy = timezone.localdate()
    inicio = hoy - timedelta(days=max(dias, 1))

    ventas = selector_documentos.consultar_facturas(
        clase="venta",
        fecha_desde=inicio,
        fecha_hasta=hoy,
        tercero_id=tercero_id,
    )
    compras = selector_documentos.consultar_facturas(
        clase="compra",
        fecha_desde=inicio,
        fecha_hasta=hoy,
        tercero_id=tercero_id,
    )

    agg_ventas = ventas.aggregate(
        cantidad=Count("id"),
        total=Sum("tot_gran_total"),
    )
    agg_compras = compras.aggregate(
        cantidad=Count("id"),
        total=Sum("tot_gran_total"),
    )

    cxc = selector_cxc.documentos_pendientes(tercero_id=tercero_id)
    saldo_cxc = cxc.aggregate(total=Sum("saldo"))["total"] or Decimal("0")

    return {
        "periodo_dias": dias,
        "fecha_desde": inicio.isoformat(),
        "fecha_hasta": hoy.isoformat(),
        "ventas": {
            "cantidad_documentos": agg_ventas["cantidad"] or 0,
            "total": float(agg_ventas["total"] or 0),
        },
        "compras": {
            "cantidad_documentos": agg_compras["cantidad"] or 0,
            "total": float(agg_compras["total"] or 0),
        },
        "cartera_cxc": {
            "documentos_pendientes": cxc.count(),
            "saldo_total": float(saldo_cxc),
        },
        "nota_cartera": ("Saldo CxC actual del sistema; no es snapshot histórico."),
    }
