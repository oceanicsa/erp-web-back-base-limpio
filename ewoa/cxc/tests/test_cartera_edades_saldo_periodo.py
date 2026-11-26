"""Cartera por edades — saldo previo con último cierre mensual disponible."""

from decimal import Decimal

import pytest

from ewoa.cxc.models import SaldoCxc
from ewoa.cxc.services.cartera_edades_cxc_service import CarteraEdadesCxcService
from ewoa.inventory.models.documentos import Documento


@pytest.mark.django_db
class TestCarteraEdadesSaldoMapPeriodo:
    def test_usa_ultimo_saldo_mensual_si_falta_cierre_mes_anterior(self):
        documento = Documento.objects.order_by("id").first()
        if documento is None:
            pytest.skip("Requiere al menos un documento en la BD de prueba")

        SaldoCxc.objects.create(
            documento=documento,
            anio=2026,
            mes=8,
            saldo=Decimal("1400000"),
        )
        resultado = CarteraEdadesCxcService._build_saldo_map_periodo_anterior(
            [documento.id],
            2026,
            9,
        )
        assert resultado[documento.id] == Decimal("1400000")
