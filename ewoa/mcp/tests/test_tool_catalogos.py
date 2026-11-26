import pytest

from ewoa.inventory.tests.factories import FormaDePagoFactory
from ewoa.mcp.context.ejecucion import McpExecutionContext
from ewoa.mcp.tools.catalogos import ListarFormasPago, ListarVendedores
from ewoa.users.tests.factories import AdminFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def contexto_movimientos():
    admin = AdminFactory()
    return McpExecutionContext(
        usuario=admin,
        empresa_id=getattr(admin, "empresa_id", 1) or 1,
        client_id="abc",
        scopes=frozenset({"erp:movimientos:read"}),
        jti="j-1",
    )


def test_listar_formas_pago(contexto_movimientos):
    FormaDePagoFactory(descripcion="Efectivo MCP", activo=True)

    salida = ListarFormasPago().ejecutar({}, contexto_movimientos)

    assert salida["datos"]["cantidad"] >= 1
    fila = next(
        f for f in salida["datos"]["formas_pago"] if f["descripcion"] == "Efectivo MCP"
    )
    assert "id" in fila
    assert "metodo_pago_dian" in fila


def test_listar_vendedores(contexto_movimientos):
    from ewoa.common.tests.factories import VendedoresFactory

    VendedoresFactory(nombre="Vendedor MCP Test", activo=True)

    salida = ListarVendedores().ejecutar({}, contexto_movimientos)

    assert salida["datos"]["cantidad"] >= 1
    assert any(
        v["nombre"] == "Vendedor MCP Test" for v in salida["datos"]["vendedores"]
    )
