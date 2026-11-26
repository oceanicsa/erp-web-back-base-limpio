"""Tests de resources MCP."""

import json

import pytest

from ewoa.inventory.tests.factories import ProductoFactory
from ewoa.mcp.constants import URI_PRODUCTOS, URI_TERCEROS
from ewoa.mcp.context.ejecucion import McpExecutionContext
from ewoa.mcp.protocol.dispatcher import despachar
from ewoa.mcp.protocol.errores import ErrorPermisoFaltante
from ewoa.mcp.resources.productos import ResourceProductos
from ewoa.mcp.resources.terceros import ResourceTerceros
from ewoa.users.tests.factories import AdminFactory, UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def contexto_completo():
    admin = AdminFactory()
    return McpExecutionContext(
        usuario=admin,
        empresa_id=getattr(admin, "empresa_id", 1) or 1,
        client_id="abc",
        scopes=frozenset(
            {
                "erp:productos:read",
                "erp:terceros:read",
                "erp:movimientos:read",
                "erp:cartera:read",
            }
        ),
        jti="j-1",
    )


def test_resources_list_expone_recursos_registrados(contexto_completo):
    resultado = despachar("resources/list", {}, contexto_completo)

    uris = {r["uri"] for r in resultado["resources"]}
    assert "erp://productos" in uris
    assert "erp://terceros" in uris
    assert "erp://vendedores" in uris
    assert "erp://formas-pago" in uris
    assert "erp://facturas-venta" in uris
    assert "erp://facturas-compra" in uris
    assert "erp://cartera-cxc" in uris
    assert "erp://cartera-cxp" in uris
    assert "erp://existencias" in uris
    assert len(resultado["resources"]) == 9


def test_resources_list_filtra_por_scope():
    admin = AdminFactory()
    contexto = McpExecutionContext(
        usuario=admin,
        empresa_id=1,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
        jti="j-1",
    )

    resultado = despachar("resources/list", {}, contexto)

    assert len(resultado["resources"]) == 2
    uris = {r["uri"] for r in resultado["resources"]}
    assert URI_PRODUCTOS in uris
    assert "erp://existencias" in uris


def test_resources_read_productos(contexto_completo):
    ProductoFactory(codigo="MCP-001", descripcion="Producto Resource Test")

    resultado = despachar("resources/read", {"uri": URI_PRODUCTOS}, contexto_completo)

    contenido = resultado["contents"][0]
    assert contenido["uri"] == URI_PRODUCTOS
    datos = json.loads(contenido["text"])
    assert datos["total_activos"] >= 1
    assert "esquema" in datos
    assert any(p["codigo"] == "MCP-001" for p in datos["muestra"])


def test_resources_read_terceros_sin_permiso():
    usuario = UserFactory()
    contexto = McpExecutionContext(
        usuario=usuario,
        empresa_id=1,
        client_id="abc",
        scopes=frozenset({"erp:terceros:read"}),
        jti="j-1",
    )

    with pytest.raises(ErrorPermisoFaltante):
        ResourceTerceros().leer(contexto)
