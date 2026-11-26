"""Pruebas de utilidades de formateo."""

from datetime import datetime
from unittest.mock import patch

import pytest

from ewoa.pdf_templates.templatetags.number_format import formato_fecha_impresion
from ewoa.utils.formatters import formato_nit_colombiano


@pytest.mark.unit
def test_formato_nit_colombiano_miles_y_dv():
    assert formato_nit_colombiano("901057473") == "901.057.473"
    assert formato_nit_colombiano("901057473-1") == "901.057.473-1"
    assert formato_nit_colombiano("901.057.473") == "901.057.473"
    assert formato_nit_colombiano(901057473) == "901.057.473"


@pytest.mark.unit
def test_formato_nit_colombiano_na_y_vacio():
    assert formato_nit_colombiano(None) == ""
    assert formato_nit_colombiano("") == ""
    assert formato_nit_colombiano("N/A") == "N/A"


@pytest.mark.unit
def test_formato_nit_colombiano_no_numerico_sin_tocar():
    assert formato_nit_colombiano("ABC123") == "ABC123"


@pytest.mark.unit
def test_formato_fecha_impresion_como_pais_imprimir():
    """Mismo formato que exporter / pais.imprimir: DD/MM/YYYY hh:mm:ss AM/PM."""
    assert (
        formato_fecha_impresion(datetime(2026, 8, 3, 10, 53, 55))
        == "03/08/2026 10:53:55 AM"
    )
    assert (
        formato_fecha_impresion(datetime(2026, 8, 3, 15, 5, 1))
        == "03/08/2026 03:05:01 PM"
    )


@pytest.mark.unit
def test_formato_fecha_impresion_none_usa_ahora():
    fake_now = datetime(2026, 1, 2, 9, 8, 7)
    with patch(
        "ewoa.pdf_templates.templatetags.number_format.timezone.localtime",
        return_value=fake_now,
    ):
        assert formato_fecha_impresion(None) == "02/01/2026 09:08:07 AM"
        assert formato_fecha_impresion("") == "02/01/2026 09:08:07 AM"
