"""Consecutivos estilo factura con resolución: max(tabla, max usado) + 1."""

from __future__ import annotations

from django.db.models import Max, QuerySet


def max_numero_serie(queryset: QuerySet, campo_numero: str) -> int:
    return int(queryset.aggregate(m=Max(campo_numero))["m"] or 0)


def siguiente_consecutivo_max_mas_uno(
    max_usado: int, consecutivo_almacenado: int
) -> int:
    base = max(int(consecutivo_almacenado or 0), int(max_usado or 0))
    return base + 1


def consecutivo_tras_eliminar_ultimo(
    consecutivo_almacenado: int, numero_eliminado: int
) -> int | None:
    """Si el eliminado era el último registrado en tabla, decrementa (reutiliza al crear)."""
    if int(consecutivo_almacenado) == int(numero_eliminado):
        return int(numero_eliminado) - 1
    return None
