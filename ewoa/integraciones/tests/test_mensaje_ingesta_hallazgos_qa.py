"""
Validación estructural ingesta (hallazgos PDF pasarela).
"""

# pylint: disable=protected-access

from __future__ import annotations

import pytest

from ewoa.integraciones.errors.errores_integracion import IntegracionValidacionError
from ewoa.integraciones.registry.entidades import ENTIDAD_PRODUCTOS, ENTIDAD_TERCEROS
from ewoa.integraciones.services.mensaje_ingesta_service import (
    IntegracionMensajeIngestaService,
)

pytestmark = pytest.mark.django_db


def test_tercero_rechaza_sin_apellido_en_ingesta():
    with pytest.raises(IntegracionValidacionError) as excinfo:
        IntegracionMensajeIngestaService._validar_payload_entrada(
            ENTIDAD_TERCEROS,
            [
                {
                    "nit": "901234567",
                    "primerNombre": "Prueba",
                }
            ],
        )
    campos = {e["campo"] for e in excinfo.value.errores_campo}
    assert "apellido" in campos


def test_producto_rechaza_sin_tarifa_ni_porcentaje_iva():
    with pytest.raises(IntegracionValidacionError) as excinfo:
        IntegracionMensajeIngestaService._validar_payload_entrada(
            ENTIDAD_PRODUCTOS,
            [{"codigo": "P1", "descripcion": "X"}],
        )
    campos = {e["campo"] for e in excinfo.value.errores_campo}
    assert "tarifa_iva" in campos


def test_producto_acepta_porcentaje_iva_en_ingesta():
    IntegracionMensajeIngestaService._validar_payload_entrada(
        ENTIDAD_PRODUCTOS,
        [{"codigo": "P2", "descripcion": "Y", "porcentaje_iva": 19}],
    )
