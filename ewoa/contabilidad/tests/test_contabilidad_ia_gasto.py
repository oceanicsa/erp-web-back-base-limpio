"""
Tests contabilización IA — modo gasto.
"""

from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.services.contabilidad_ia_motor_lineas_fijas import (
    generar_lineas_fiscales_gasto_desde_contexto,
)
from ewoa.contabilidad.services.motor_reglas_contables.forma_pago_reglas_v1 import (
    LineaAsientoPropuesta,
)

pytestmark = pytest.mark.django_db


@patch(
    "ewoa.contabilidad.services.contabilidad_ia_motor_lineas_fijas."
    "generar_lineas_gasto_desde_contexto"
)
def test_fijas_gasto_omiten_capa_base(mock_generar):
    base = LineaAsientoPropuesta(
        cuenta_contable_id=1,
        valor_movimiento=Decimal("100"),
        debito_credito=DebitoCreditoChoices.DEBITO,
        regla_motor={"capa": "gasto", "subcapa": "base"},
    )
    iva = LineaAsientoPropuesta(
        cuenta_contable_id=2,
        valor_movimiento=Decimal("19"),
        debito_credito=DebitoCreditoChoices.DEBITO,
        regla_motor={"capa": "gasto", "subcapa": "iva"},
    )
    mock_generar.return_value = [base, iva]
    ctx = MagicMock()
    salida = generar_lineas_fiscales_gasto_desde_contexto(ctx)
    mock_generar.assert_called_once_with(ctx, omitir_capa_base=True)
    assert salida == [base, iva]
