"""
Tests contabilización IA — compra solo activo fijo.
"""

from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.services.contabilidad_ia_motor_lineas_fijas import (
    generar_lineas_fiscales_activo_fijo_desde_contexto,
)
from ewoa.contabilidad.services.contabilidad_ia_operacion import (
    resolver_operacion_contabilidad_ia,
)
from ewoa.contabilidad.services.motor_reglas_contables.forma_pago_reglas_v1 import (
    LineaAsientoPropuesta,
)

pytestmark = pytest.mark.django_db


def test_operacion_compra_activo():
    ctx = MagicMock()
    ctx.es_modo_gasto = False
    ctx.lineas_af = [MagicMock()]
    ctx.items = []
    assert resolver_operacion_contabilidad_ia(ctx) == "compra_activo"


@patch(
    "ewoa.contabilidad.services.contabilidad_ia_motor_lineas_fijas."
    "generar_lineas_activo_fijo_desde_contexto"
)
def test_fijas_af_omiten_capa_activo(mock_generar):
    activo = LineaAsientoPropuesta(
        cuenta_contable_id=1,
        valor_movimiento=Decimal("1000"),
        debito_credito=DebitoCreditoChoices.DEBITO,
        regla_motor={"capa": "activo_fijo", "subcapa": "activo_fijo"},
    )
    iva = LineaAsientoPropuesta(
        cuenta_contable_id=2,
        valor_movimiento=Decimal("190"),
        debito_credito=DebitoCreditoChoices.DEBITO,
        regla_motor={"capa": "activo_fijo", "subcapa": "iva_af"},
    )
    mock_generar.return_value = [activo, iva]
    ctx = MagicMock()
    salida = generar_lineas_fiscales_activo_fijo_desde_contexto(ctx)
    mock_generar.assert_called_once_with(ctx, omitir_capa_activo=True)
    assert salida == [activo, iva]
