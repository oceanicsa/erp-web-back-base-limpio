# pylint: disable=redefined-outer-name

import pytest

from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.mcp_oceanic.informe_filtros import (
    enriquecer_filtros_informe,
    extraer_filtros_desde_argumentos,
)

pytestmark = pytest.mark.django_db


def test_extrae_fecha_en_raiz():
    BodegaFactory(activo=True, descripcion="Bodega Norte")
    args = {
        "informe_codigo": "pos_cuadre_caja",
        "fecha": "26/10/2026",
        "bodega_nombre": "Norte",
    }
    bruto = extraer_filtros_desde_argumentos(args)
    out = enriquecer_filtros_informe(bruto)
    assert out["fecha"] == "2026-10-26"


def test_extrae_fecha_desde_hasta_igual():
    args = {
        "filtros": {"fecha_desde": "2026-10-26", "fecha_hasta": "2026-10-26"},
    }
    bruto = extraer_filtros_desde_argumentos(args)
    out = enriquecer_filtros_informe(bruto)
    assert out["fecha"] == "2026-10-26"
