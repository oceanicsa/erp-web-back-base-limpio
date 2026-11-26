"""Pruebas utilidades PUC."""

import pytest

from ewoa.contabilidad.utils.puc_cuenta import cuenta_visible_nivel, nivel_cuenta_puc


@pytest.mark.unit
def test_nivel_cuenta_puc_longitudes_colombia():
    assert nivel_cuenta_puc("1") == 1
    assert nivel_cuenta_puc("11") == 2
    assert nivel_cuenta_puc("1105") == 3
    assert nivel_cuenta_puc("110505") == 4
    assert nivel_cuenta_puc("11050507") == 5
    assert cuenta_visible_nivel("11050507", 6) is True
    assert cuenta_visible_nivel("11050507", 4) is False
