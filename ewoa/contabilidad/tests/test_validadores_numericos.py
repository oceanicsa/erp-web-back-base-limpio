"""Pruebas — validación de rangos numéricos en contabilidad."""

from decimal import Decimal

import pytest

from ewoa.contabilidad.utils.validadores_numericos import (
    INTEGER_MAX,
    decimal_en_rango,
    entero_en_rango,
)


def test_decimal_en_rango_limite_maximo_20_6():
    assert decimal_en_rango(
        Decimal("99999999999999.999999"), max_digits=20, decimal_places=6
    )
    assert not decimal_en_rango(
        Decimal("100000000000000"), max_digits=20, decimal_places=6
    )


def test_entero_en_rango_limite_integer_max():
    assert entero_en_rango(INTEGER_MAX)
    assert not entero_en_rango(INTEGER_MAX + 1)
