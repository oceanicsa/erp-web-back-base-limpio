"""Pruebas unitarias del cálculo de ajuste al peso en pagos CxP."""

from decimal import Decimal
from unittest.mock import patch

import pytest

from ewoa.cxp.models import TipoDocumentoEgresoChoices
from ewoa.cxp.services.comprobante_egreso_cxp_service import (
    _ajuste_micro_linea_por_faltante,
    _ajuste_y_valor_saldo_linea_pago,
)


@pytest.mark.parametrize(
    "saldo,vp,tope,esperado",
    [
        (Decimal("59500"), Decimal("59000"), Decimal("500"), Decimal("500")),
        (Decimal("59500"), Decimal("59000"), Decimal("499"), Decimal("0")),
        (Decimal("1000"), Decimal("1000"), Decimal("500"), Decimal("0")),
        (Decimal("1000"), Decimal("999"), Decimal("500"), Decimal("1")),
    ],
)
def test_ajuste_micro_linea_por_faltante(saldo, vp, tope, esperado):
    with patch(
        "ewoa.cxp.services.comprobante_egreso_cxp_service._max_ajuste_al_peso",
        return_value=tope,
    ):
        assert _ajuste_micro_linea_por_faltante(saldo, vp) == esperado


def test_ajuste_y_valor_saldo_linea_pago_egreso():
    with patch(
        "ewoa.cxp.services.comprobante_egreso_cxp_service._max_ajuste_al_peso",
        return_value=Decimal("500"),
    ):
        ajuste, vp_saldo = _ajuste_y_valor_saldo_linea_pago(
            Decimal("59500"),
            Decimal("59000"),
            TipoDocumentoEgresoChoices.PAGO_EGRESO,
        )
    assert ajuste == Decimal("500")
    assert vp_saldo == Decimal("59500")


def test_ajuste_y_valor_saldo_nota_credito_sin_ajuste():
    ajuste, vp_saldo = _ajuste_y_valor_saldo_linea_pago(
        Decimal("59500"),
        Decimal("59000"),
        TipoDocumentoEgresoChoices.NOTA_CREDITO,
    )
    assert ajuste == Decimal("0")
    assert vp_saldo == Decimal("59000")
