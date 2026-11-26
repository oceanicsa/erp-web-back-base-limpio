"""
Tests validador contabilización IA.
"""

from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.services.contabilidad_ia_validador import (
    ContabilidadIaValidacionError,
    validar_respuesta_ia,
)
from ewoa.contabilidad.services.motor_reglas_contables.forma_pago_reglas_v1 import (
    LineaAsientoPropuesta,
)

pytestmark = pytest.mark.django_db


def _linea_fija(valor: int) -> LineaAsientoPropuesta:
    return LineaAsientoPropuesta(
        cuenta_contable_id=1,
        valor_movimiento=Decimal(valor),
        debito_credito=DebitoCreditoChoices.CREDITO,
        regla_motor={"capa": "forma_pago"},
    )


@patch("ewoa.contabilidad.services.contabilidad_ia_validador.PlanDeCuentas")
def test_validar_cuadre_ok(mock_puc):
    cuenta = MagicMock()
    cuenta.cuenta_contable = "143501"
    mock_puc.objects.filter.return_value.first.return_value = cuenta
    lineas_fijas = [_linea_fija(100)]
    resultado = {
        "lineas": [
            {
                "cuenta": "143501",
                "naturaleza": "D",
                "valor": 100,
                "origen": "ia",
            },
        ],
    }
    validar_respuesta_ia(
        resultado=resultado,
        lineas_fijas=lineas_fijas,
        codigos_permitidos={"143501"},
    )


@patch("ewoa.contabilidad.services.contabilidad_ia_validador.PlanDeCuentas")
def test_validar_descuadrado(mock_puc):
    cuenta = MagicMock()
    cuenta.cuenta_contable = "143501"
    mock_puc.objects.filter.return_value.first.return_value = cuenta
    resultado = {
        "lineas": [
            {
                "cuenta": "143501",
                "naturaleza": "D",
                "valor": 50,
                "origen": "ia",
            },
        ],
    }
    with pytest.raises(ContabilidadIaValidacionError):
        validar_respuesta_ia(
            resultado=resultado,
            lineas_fijas=[_linea_fija(100)],
            codigos_permitidos={"143501"},
        )
