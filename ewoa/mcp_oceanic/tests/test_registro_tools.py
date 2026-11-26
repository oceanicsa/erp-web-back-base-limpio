"""Registro y listado de tools MCP Oceanic."""

import pytest

from ewoa.mcp_oceanic.registry import tools as registro

pytestmark = pytest.mark.django_db


def test_hay_tools_lectura_y_escritura():
    esperados = {
        "buscar_productos",
        "crear_tercero",
        "obtener_documento_pdf",
        "ejecutar_consulta_sql",
        "listar_informes_disponibles",
    }
    registrados = {t.nombre for t in registro.listar_registrados()}
    assert esperados.issubset(registrados)


def test_listar_para_scopes_write():
    tools = registro.listar_para(frozenset({"erp:terceros:write"}))
    nombres = {t.nombre for t in tools}
    assert "crear_tercero" in nombres
    assert "buscar_productos" not in nombres
