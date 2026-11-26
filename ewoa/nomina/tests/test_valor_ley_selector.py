"""Pruebas del selector de valores de ley (vigencia por fecha)."""

from datetime import date
from decimal import Decimal

import pytest
from django.db import IntegrityError

from ewoa.nomina.errors.errores_nomina import NominaValorLeyFaltanteError
from ewoa.nomina.models import ValorLey
from ewoa.nomina.services.motor.selector import ValorLeySelector
from ewoa.nomina.tests.factories import ValorLeyFactory


@pytest.mark.django_db
class TestValorLeySelector:
    def test_toma_la_fecha_mas_reciente_menor_o_igual(self):
        ValorLey.objects.filter(codigo=ValorLey.Codigo.SMLV).delete()
        ValorLeyFactory(
            codigo=ValorLey.Codigo.SMLV,
            fecha=date(2026, 1, 1),
            valor=Decimal("1423500"),
        )
        ValorLeyFactory(
            codigo=ValorLey.Codigo.SMLV,
            fecha=date(2026, 7, 1),
            valor=Decimal("1500000"),
        )
        ValorLeyFactory(
            codigo=ValorLey.Codigo.SMLV,
            fecha=date(2027, 1, 1),
            valor=Decimal("1600000"),
        )

        assert ValorLeySelector.vigente(
            ValorLey.Codigo.SMLV, date(2026, 9, 30)
        ) == Decimal("1500000")

    def test_no_usa_filas_futuras(self):
        ValorLey.objects.filter(
            codigo=ValorLey.Codigo.SMLV,
            fecha__lte=date(2026, 9, 30),
        ).delete()
        ValorLeyFactory(
            codigo=ValorLey.Codigo.SMLV,
            fecha=date(2027, 1, 1),
            valor=Decimal("1600000"),
        )
        with pytest.raises(NominaValorLeyFaltanteError) as exc:
            ValorLeySelector.vigente(ValorLey.Codigo.SMLV, date(2026, 9, 30))
        assert exc.value.detail["errors"][0]["code"] == "NOM_014"

    def test_unico_codigo_fecha(self):
        ValorLey.objects.filter(
            codigo=ValorLey.Codigo.SMLV,
            fecha=date(2026, 1, 1),
        ).delete()
        ValorLeyFactory(codigo=ValorLey.Codigo.SMLV, fecha=date(2026, 1, 1))
        with pytest.raises(IntegrityError):
            ValorLey.objects.create(
                codigo=ValorLey.Codigo.SMLV,
                fecha=date(2026, 1, 1),
                valor=Decimal("1"),
            )
