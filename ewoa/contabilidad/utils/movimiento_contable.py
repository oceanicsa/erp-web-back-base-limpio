"""Filtros comunes para movimientos contables en informes."""

from __future__ import annotations

from django.db.models import Q


def filtro_q_movimientos_vigentes(*, prefijo_documento: str = "documento") -> Q:
    """Excluye documentos CT anulados y movimientos cuyo origen operativo está anulado."""
    doc = prefijo_documento
    return (
        Q(**{f"{doc}__anulado": False})
        & (
            Q(**{f"{doc}__documento_inv_origen__isnull": True})
            | Q(**{f"{doc}__documento_inv_origen__anulado": False})
        )
        & (
            Q(**{f"{doc}__recibo_origen__isnull": True})
            | Q(**{f"{doc}__recibo_origen__anulado": False})
        )
        & (
            Q(**{f"{doc}__comp_egreso_origen__isnull": True})
            | Q(**{f"{doc}__comp_egreso_origen__anulado": False})
        )
    )
