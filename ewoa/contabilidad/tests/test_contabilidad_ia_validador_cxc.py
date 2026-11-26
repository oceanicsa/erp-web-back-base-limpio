"""
Validador IA — modo solo líneas fijas (CxC).
"""

from __future__ import annotations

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


def test_solo_lineas_fijas_rechaza_lineas_ia_extra():
    fijas = [
        LineaAsientoPropuesta(
            cuenta_contable_id=1,
            valor_movimiento=100,
            debito_credito=DebitoCreditoChoices.DEBITO,
        ),
        LineaAsientoPropuesta(
            cuenta_contable_id=2,
            valor_movimiento=100,
            debito_credito=DebitoCreditoChoices.CREDITO,
        ),
    ]
    resultado = {
        "lineas": [
            {
                "cuenta": "110505",
                "naturaleza": "D",
                "valor": 50,
                "origen": "ia",
            },
        ],
    }
    with pytest.raises(ContabilidadIaValidacionError) as exc_info:
        validar_respuesta_ia(
            resultado=resultado,
            lineas_fijas=fijas,
            codigos_permitidos={"110505"},
            solo_lineas_fijas=True,
        )
    assert exc_info.value.mensajes[0].startswith("En cartera CxC")
