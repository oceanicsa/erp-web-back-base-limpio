"""Filtros compartidos de vencimiento para cartera CxC y CxP."""

from __future__ import annotations

from datetime import date, timedelta

from django.db.models import QuerySet
from django.utils import timezone


def aplicar_filtros_vencimiento(
    consulta: QuerySet,
    *,
    fecha_corte: date | None = None,
    solo_vencidos: bool = False,
    dias_vencimiento_min: int | None = None,
    dias_vencimiento_max: int | None = None,
    campo_vencimiento: str = "fecha_vencimiento",
) -> QuerySet:
    """Filtra documentos pendientes por antigüedad respecto a fecha_corte."""
    corte = fecha_corte or timezone.localdate()

    if solo_vencidos:
        consulta = consulta.filter(**{f"{campo_vencimiento}__lt": corte})

    if dias_vencimiento_min is not None:
        limite = corte - timedelta(days=dias_vencimiento_min)
        consulta = consulta.filter(**{f"{campo_vencimiento}__lte": limite})

    if dias_vencimiento_max is not None:
        limite = corte - timedelta(days=dias_vencimiento_max)
        consulta = consulta.filter(**{f"{campo_vencimiento}__gte": limite})

    return consulta
