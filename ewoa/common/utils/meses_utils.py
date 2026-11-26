"""Nombres de meses en español para informes, dashboards y exportaciones."""

from __future__ import annotations

MESES_LARGOS: tuple[str, ...] = (
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
    "Cierre",
)


def _nombre_mes(mes: int) -> str:
    """Devuelve el nombre largo del mes calendario (``mes`` entre 1 y 13)."""
    if not 1 <= mes <= 13:
        raise ValueError(f"Mes fuera de rango: {mes}")
    return MESES_LARGOS[mes - 1]


def nombre_mes_largo(mes: int) -> str:
    """Devuelve el nombre completo del mes calendario (``mes`` entre 1 y 13)."""
    return _nombre_mes(mes)


def nombre_mes_corto(mes: int) -> str:
    """Devuelve la abreviatura de tres letras del mes (``mes`` entre 1 y 12)."""
    if not 1 <= mes <= 12:
        raise ValueError(f"Mes fuera de rango: {mes}")
    return _nombre_mes(mes)[:3]
