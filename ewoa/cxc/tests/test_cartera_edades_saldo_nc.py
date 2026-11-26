"""Cartera por edades — saldo coherente con NC en factura origen."""

from decimal import Decimal

import pytest

from ewoa.cxc.models.documento_saldo import DocumentoCxc
from ewoa.cxc.services.cartera_edades_cxc_service import CarteraEdadesCxcService


@pytest.mark.django_db
class TestCarteraEdadesSaldoNc:
    def test_saldo_listado_baja_si_hay_notas_credito_en_fila(self):
        doc_cxc = DocumentoCxc(
            valor_factura=Decimal("260200"),
            valor_notas_credito=Decimal("260200"),
            saldo=Decimal("260200"),
        )
        saldo = CarteraEdadesCxcService._saldo_listado_coherente_con_fila_cxc(
            doc_cxc, Decimal("260200")
        )
        assert saldo == Decimal("0")

    def test_saldo_listado_sin_nc_mantiene_calculado(self):
        doc_cxc = DocumentoCxc(
            valor_factura=Decimal("250200"),
            valor_notas_credito=Decimal("0"),
            saldo=Decimal("250200"),
        )
        saldo = CarteraEdadesCxcService._saldo_listado_coherente_con_fila_cxc(
            doc_cxc, Decimal("250200")
        )
        assert saldo == Decimal("250200")
