"""
Headers extra y plantilla de cuerpo POST.
"""

from __future__ import annotations

import pytest

from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.services.conexion_plantilla_util import (
    renderizar_plantilla_cuerpo,
)
from ewoa.integraciones.services.integracion_http_externo_util import (
    normalizar_headers_extra,
)

pytestmark = pytest.mark.django_db


def test_normalizar_headers_extra_lista():
    raw = [
        {"nombre": "X-Tenant", "valor": "abc"},
        {"name": "Accept", "value": "application/json"},
    ]
    assert normalizar_headers_extra(raw) == {
        "X-Tenant": "abc",
        "Accept": "application/json",
    }


def test_plantilla_sustituye_data_y_lote():
    plantilla = {
        "syncId": "{{ejecucion_codigo}}",
        "page": "{{lote}}",
        "records": "{{data}}",
    }
    out = renderizar_plantilla_cuerpo(
        plantilla,
        variables={
            "ejecucion_codigo": "EJ-000001",
            "lote": 2,
            "data": [{"id": 1}],
        },
    )
    assert out["syncId"] == "EJ-000001"
    assert out["page"] == 2
    assert out["records"] == [{"id": 1}]


def test_plantilla_variable_desconocida():
    with pytest.raises(IntegracionNegocioError):
        renderizar_plantilla_cuerpo({"x": "{{no_existe}}"}, variables={})
