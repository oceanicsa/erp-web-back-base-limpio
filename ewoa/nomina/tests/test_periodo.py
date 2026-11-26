from datetime import date

import pytest

from ewoa.nomina.errors.errores_nomina import NominaPeriodoError
from ewoa.nomina.services.periodo import nombre_default, resolver_periodo


def test_mensual_septiembre_2026():
    inicio, fin = resolver_periodo(1, 2026, 9, None)
    assert (inicio, fin) == (date(2026, 9, 1), date(2026, 9, 30))


def test_quincena_segunda_febrero_2026():
    inicio, fin = resolver_periodo(2, 2026, 2, 2)
    assert (inicio, fin) == (date(2026, 2, 16), date(2026, 2, 28))


def test_quincena_primera():
    inicio, fin = resolver_periodo(2, 2026, 9, 1)
    assert (inicio, fin) == (date(2026, 9, 1), date(2026, 9, 15))


def test_mensual_rechaza_quincena():
    with pytest.raises(NominaPeriodoError):
        resolver_periodo(1, 2026, 9, 1)


def test_quincenal_exige_quincena():
    with pytest.raises(NominaPeriodoError):
        resolver_periodo(2, 2026, 9, None)


def test_nombre_default_septiembre():
    assert nombre_default(9, 2026) == "Nómina Septiembre 2026"
