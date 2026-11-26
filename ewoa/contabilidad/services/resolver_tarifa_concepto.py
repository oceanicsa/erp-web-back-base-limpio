"""Resolución de tarifas de retención a partir del concepto (catálogo Admin).

Reutilizado por parametrización de grupos de producto y de gastos individuales.
Las tarifas nunca se digitan en tenant; siempre se leen del concepto.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal

from ewoa.contabilidad.models.concepto_retencion import ConceptoRetencion

CalidadTercero = Literal["declarante", "no_declarante"]


def serializar_tarifas_concepto(concepto: ConceptoRetencion | None) -> dict[str, Any]:
    """Campos de solo lectura derivados del concepto (API de parametrización)."""
    if concepto is None:
        return {
            "concepto_retencion": None,
            "concepto_retencion_desc": "",
            "concepto_retencion_anio": None,
            "pct_declarante": None,
            "pct_no_declarante": None,
            "valor_base_uvt": None,
        }
    return {
        "concepto_retencion": concepto.pk,
        "concepto_retencion_desc": getattr(concepto, "concepto", "") or "",
        "concepto_retencion_anio": getattr(concepto, "anio", None),
        "pct_declarante": str(concepto.pct_declarante),
        "pct_no_declarante": str(concepto.pct_no_declarante),
        "valor_base_uvt": str(concepto.valor_base_uvt),
    }


def resolver_tarifa_por_concepto(
    concepto_id: int | None,
    calidad_tercero: CalidadTercero,
) -> Decimal | None:
    """
    Devuelve el % aplicable según calidad del tercero.

    Si no hay concepto (gasto/producto sin parametrizar), retorna ``None`` —
    el motor debe omitir retención automática sin romper el flujo.
    """
    if concepto_id in (None, ""):
        return None
    try:
        pk = int(concepto_id)
    except (TypeError, ValueError):
        return None

    concepto = ConceptoRetencion.objects.filter(pk=pk).first()
    if concepto is None:
        return None

    if calidad_tercero == "declarante":
        return concepto.pct_declarante
    return concepto.pct_no_declarante
