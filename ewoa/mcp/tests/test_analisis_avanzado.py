"""Tests de análisis avanzado."""

import pytest

from ewoa.common.tests.factories import TerceroFactory
from ewoa.mcp.context.ejecucion import McpExecutionContext
from ewoa.mcp.tools.analisis import AnalizarTerceros
from ewoa.users.tests.factories import AdminFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def contexto_terceros():
    admin = AdminFactory()
    return McpExecutionContext(
        usuario=admin,
        empresa_id=getattr(admin, "empresa_id", 1) or 1,
        client_id="abc",
        scopes=frozenset({"erp:terceros:read"}),
        jti="j-1",
    )


def test_analizar_terceros_por_tipo(contexto_terceros):
    TerceroFactory(descripcion="C1", es_cliente=True, es_proveedor=False)
    TerceroFactory(descripcion="P1", es_cliente=False, es_proveedor=True)

    salida = AnalizarTerceros().ejecutar({"agrupar_por": "tipo"}, contexto_terceros)

    etiquetas = {g["etiqueta"] for g in salida["datos"]["grupos"]}
    assert "Clientes" in etiquetas or "Proveedores" in etiquetas
