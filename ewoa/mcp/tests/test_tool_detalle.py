"""Tests de tools de detalle."""

import pytest

from ewoa.common.tests.factories import TerceroFactory
from ewoa.inventory.tests.factories import ProductoFactory
from ewoa.mcp.context.ejecucion import McpExecutionContext
from ewoa.mcp.protocol.errores import ErrorMcp
from ewoa.mcp.tools.detalle import ObtenerProducto, ObtenerTercero
from ewoa.users.tests.factories import AdminFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def contexto_productos():
    admin = AdminFactory()
    return McpExecutionContext(
        usuario=admin,
        empresa_id=getattr(admin, "empresa_id", 1) or 1,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
        jti="j-1",
    )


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


def test_obtener_producto_por_id(contexto_productos):
    producto = ProductoFactory(codigo="DET-01", descripcion="Detalle test")

    salida = ObtenerProducto().ejecutar(
        {"producto_id": producto.id}, contexto_productos
    )

    assert salida["datos"]["producto"]["codigo"] == "DET-01"
    assert "existencias" in salida["datos"]["producto"]


def test_obtener_producto_inexistente(contexto_productos):
    with pytest.raises(ErrorMcp):
        ObtenerProducto().ejecutar({"producto_id": 999999}, contexto_productos)


def test_obtener_tercero_por_id(contexto_terceros):
    tercero = TerceroFactory(identificacion="800111222", descripcion="Tercero Detalle")

    salida = ObtenerTercero().ejecutar({"tercero_id": tercero.id}, contexto_terceros)

    assert salida["datos"]["tercero"]["identificacion"] == "800111222"
