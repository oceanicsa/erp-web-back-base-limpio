"""
Carga de registros tenant para envío salida.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.integraciones.services.conexion_salida_carga_service import (
    cargar_registros_para_envio,
)

pytestmark = pytest.mark.django_db

_LISTAR = (
    "ewoa.integraciones.services.conexion_salida_carga_service."
    "IntegracionSalidaService.listar"
)


@patch(_LISTAR)
def test_carga_agrega_varias_paginas(mock_listar):
    empresa = SuscriptorEmpresaFactory()

    def side_effect(*, empresa, entidad, params):
        page = int(params["page"])
        if page == 1:
            return {
                "data": [{"identificacion": "1"}],
                "meta": {"totalPages": 2},
            }
        return {
            "data": [{"identificacion": "2"}],
            "meta": {"totalPages": 2},
        }

    mock_listar.side_effect = side_effect
    filas = cargar_registros_para_envio(
        empresa_id=empresa.id,
        entidad="terceros",
        filtros={},
        cursor={},
    )
    assert len(filas) == 2
    assert mock_listar.call_count == 2


@patch(_LISTAR)
def test_carga_pasa_updated_since_desde_cursor(mock_listar):
    empresa = SuscriptorEmpresaFactory()
    mock_listar.return_value = {"data": [], "meta": {"totalPages": 1}}
    cargar_registros_para_envio(
        empresa_id=empresa.id,
        entidad="productos",
        filtros={"q": "abc"},
        cursor={"updated_since": "2026-01-01T00:00:00+00:00"},
    )
    params = mock_listar.call_args.kwargs["params"]
    assert params["updated_since"] == "2026-01-01T00:00:00+00:00"
    assert params["q"] == "abc"


@patch(_LISTAR)
def test_carga_omite_updated_since_si_catalogo_completo(mock_listar):
    empresa = SuscriptorEmpresaFactory()
    mock_listar.return_value = {"data": [], "meta": {"totalPages": 1}}
    cargar_registros_para_envio(
        empresa_id=empresa.id,
        entidad="productos",
        filtros={"alcance_envio": "completo"},
        cursor={"updated_since": "2026-01-01T00:00:00+00:00"},
    )
    params = mock_listar.call_args.kwargs["params"]
    assert "updated_since" not in params
