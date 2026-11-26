"""
Tests formato decimal NEL.
"""

from ewoa.nomina.services.faclatam.formato import formatear_numero_2dec


def test_formatear_dos_decimales():
    assert formatear_numero_2dec("1000.5") == "1000.50"
    assert formatear_numero_2dec(0) == "0.00"
