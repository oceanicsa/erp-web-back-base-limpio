"""Pull/envío: util HTTP y mapeo de campos."""

from __future__ import annotations

import pytest

from ewoa.integraciones.models.conexion_campo import (
    IntegracionConexionCampo,
    TipoOrigenConexionCampo,
)
from ewoa.integraciones.services.conexion_mapeo_service import (
    IntegracionConexionMapeoService,
)
from ewoa.integraciones.services.integracion_http_externo_util import (
    extraer_valor_ruta,
)

pytestmark = pytest.mark.django_db


def test_extraer_ruta_datos_anidada():
    data = {"data": {"items": [{"codigo": "A"}]}}
    items = extraer_valor_ruta(data, "data.items")
    assert len(items) == 1
    assert items[0]["codigo"] == "A"


def test_mapeo_campo_y_equivalencia():
    campo_codigo = IntegracionConexionCampo(
        campo_oceanic="codigo",
        tipo_origen=TipoOrigenConexionCampo.CAMPO,
        origen="sku",
        habilitado=True,
    )
    campo_iva = IntegracionConexionCampo(
        campo_oceanic="porcentaje_iva",
        tipo_origen=TipoOrigenConexionCampo.EQUIVALENCIA,
        origen="iva_id",
        equivalencias={"1": 19, "2": 5},
        habilitado=True,
    )
    out = IntegracionConexionMapeoService.mapear_registro(
        {"sku": "P1", "iva_id": "1"},
        [campo_codigo, campo_iva],
    )
    assert out["codigo"] == "P1"
    assert out["porcentaje_iva"] == 19
