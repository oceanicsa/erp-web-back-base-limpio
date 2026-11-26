"""Utilidades para columnas Excel por letra (A, M, AA, AS)."""

from __future__ import annotations

import re

_COLUMNA_EXCEL_RE = re.compile(r"^[A-Z]{1,3}$")


def normalizar_columna_excel(valor: str) -> str:
    letra = str(valor or "").strip().upper()
    if not _COLUMNA_EXCEL_RE.fullmatch(letra):
        raise ValueError(f"Columna Excel no válida: {valor!r}")
    return letra


def columna_excel_a_indice_1based(letra: str) -> int:
    """Convierte letra de columna a índice 1-based (A=1, M=13, AA=27)."""
    normalizada = normalizar_columna_excel(letra)
    indice = 0
    for char in normalizada:
        indice = indice * 26 + (ord(char) - ord("A") + 1)
    return indice


def columna_excel_a_indice_xlwt(letra: str) -> int:
    """Índice 0-based para ``ws.write(fila, col, ...)``."""
    return columna_excel_a_indice_1based(letra) - 1
