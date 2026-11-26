"""
Validación 422 de entrada recibos-caja.
"""

# pylint: disable=protected-access

import pytest

from ewoa.integraciones.errors.errores_integracion import IntegracionValidacionError
from ewoa.integraciones.registry.entidades import ENTIDAD_RECIBOS_CAJA
from ewoa.integraciones.services.mensaje_ingesta_service import (
    IntegracionMensajeIngestaService,
)

pytestmark = pytest.mark.django_db


def test_recibo_tipo_recibo_exige_bodega_y_cuentas():
    with pytest.raises(IntegracionValidacionError) as excinfo:
        IntegracionMensajeIngestaService._validar_payload_entrada(
            ENTIDAD_RECIBOS_CAJA,
            [
                {
                    "tipo_documento": "recibo",
                    "fecha": "2026-04-10",
                    "tercero": 1,
                }
            ],
        )
    campos = {e["campo"] for e in excinfo.value.errores_campo}
    assert "bodega" in campos
    assert "valor_cuenta_bancaria" in campos


def test_recibo_tercero_nit_legacy_pasa_422():
    IntegracionMensajeIngestaService._validar_payload_entrada(
        ENTIDAD_RECIBOS_CAJA,
        [
            {
                "tipo_documento": "recibo",
                "fecha": "2026-04-10",
                "tercero_nit": "900317001",
                "bodega": 1,
                "valor_cuenta_bancaria": [{"cuenta_bancaria_caja": 1, "valor": "1"}],
            }
        ],
    )
