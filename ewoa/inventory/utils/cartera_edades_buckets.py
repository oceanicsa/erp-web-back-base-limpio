"""Rangos fijos de cartera por edades (CxC y CxP): 1-30, 31-60, 61-90, 91+."""

from __future__ import annotations

from typing import List, Tuple

PLAZOS_CARTERA_EDADES: Tuple[int, ...] = (30, 60, 90)
BUCKET_LABELS_CARTERA_EDADES: Tuple[str, ...] = ("1-30", "31-60", "61-90", "91+")
PLAZOS_CARTERA_EDADES_DISPLAY = ", ".join(BUCKET_LABELS_CARTERA_EDADES)


def bucket_labels() -> List[str]:
    return list(BUCKET_LABELS_CARTERA_EDADES)


def bucket_index(dias_vencido: int) -> int:
    if dias_vencido <= 30:
        return 0
    if dias_vencido <= 60:
        return 1
    if dias_vencido <= 90:
        return 2
    return 3


def bucket_indices(dias_vencido: int) -> List[int]:
    return [bucket_index(dias_vencido)]
