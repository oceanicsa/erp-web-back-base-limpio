"""Validación de rangos numéricos antes de persistir (evita 500 por overflow en BD)."""

from __future__ import annotations

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import DecimalValidator, MaxValueValidator

# Límites PostgreSQL / Django IntegerField y PositiveIntegerField
INTEGER_MAX = 2147483647
POSITIVE_SMALL_INTEGER_MAX = 32767


def decimal_en_rango(
    valor: Decimal,
    *,
    max_digits: int,
    decimal_places: int,
) -> bool:
    """True si el valor cabe en DecimalField(max_digits, decimal_places)."""
    try:
        DecimalValidator(max_digits, decimal_places)(valor)
        return True
    except ValidationError:
        return False


def entero_en_rango(valor: int, *, maximo: int = INTEGER_MAX) -> bool:
    """True si el entero no supera el máximo permitido por IntegerField."""
    try:
        MaxValueValidator(maximo)(valor)
        return True
    except ValidationError:
        return False
