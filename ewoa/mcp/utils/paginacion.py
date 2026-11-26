"""Utilidades de paginación para respuestas MCP."""

from __future__ import annotations

from typing import Any, TypeVar

from django.db.models import QuerySet

from ewoa.mcp.utils.argumentos import normalizar_limite, normalizar_offset

T = TypeVar("T")

__all__ = [
    "metadatos_paginacion",
    "normalizar_limite",
    "normalizar_offset",
    "paginar_queryset",
]


def paginar_queryset(
    consulta: QuerySet[T],
    *,
    offset: int,
    limite: int,
) -> tuple[list[T], bool]:
    """Devuelve la página solicitada y si hay más filas después."""
    ventana = list(consulta[offset : offset + limite + 1])
    hay_mas = len(ventana) > limite
    return ventana[:limite], hay_mas


def metadatos_paginacion(
    *,
    offset: int,
    limite: int,
    cantidad: int,
    hay_mas: bool,
) -> dict[str, Any]:
    return {
        "offset": offset,
        "limite": limite,
        "cantidad": cantidad,
        "hay_mas": hay_mas,
    }
