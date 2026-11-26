from decimal import Decimal

import pytest

from ewoa.importer.utils import _parse_type


def test_parse_decimal_normaliza_separadores_es():
    assert _parse_type(Decimal, "1.234,56") == Decimal("1234.56")
    assert _parse_type(Decimal, "1234,56") == Decimal("1234.56")
    assert _parse_type(Decimal, "1,234.56") == Decimal("1234.56")


def test_parse_decimal_negativo_con_parentesis():
    assert _parse_type(Decimal, "(1234,56)") == Decimal("-1234.56")


def test_parse_decimal_invalid_levanta_value_error():
    with pytest.raises(ValueError):
        _parse_type(Decimal, "abc")
