import pytest
from django.contrib.auth.models import Permission

from ewoa.inventory.tests.factories import ProductoFactory
from ewoa.mcp.context.ejecucion import McpExecutionContext
from ewoa.mcp.protocol.errores import ErrorPermisoFaltante
from ewoa.mcp.tools.productos import BuscarProductos
from ewoa.users.tests.factories import AdminFactory, UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def contexto_admin():
    admin = AdminFactory()
    return McpExecutionContext(
        usuario=admin,
        empresa_id=getattr(admin, "empresa_id", 1) or 1,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
        jti="j-1",
    )


def test_encuentra_por_fragmento_de_descripcion(contexto_admin):
    ProductoFactory(codigo="P001", descripcion="Coca Cola 350ml")
    ProductoFactory(codigo="P002", descripcion="Agua sin gas")

    salida = BuscarProductos().ejecutar({"texto": "coca"}, contexto_admin)

    assert len(salida["datos"]["productos"]) == 1
    assert salida["datos"]["productos"][0]["codigo"] == "P001"


def test_encuentra_por_codigo(contexto_admin):
    ProductoFactory(codigo="ABC123", descripcion="Producto cualquiera")

    salida = BuscarProductos().ejecutar({"texto": "ABC123"}, contexto_admin)

    assert len(salida["datos"]["productos"]) == 1


def test_el_resumen_menciona_la_empresa_y_el_conteo(contexto_admin):
    ProductoFactory(codigo="P001", descripcion="Coca Cola 350ml")

    salida = BuscarProductos().ejecutar({"texto": "coca"}, contexto_admin)

    assert "1" in salida["resumen"]
    assert contexto_admin.empresa_nombre in salida["resumen"]


def test_respeta_el_limite_maximo(contexto_admin):
    for indice in range(10):
        ProductoFactory(codigo=f"P{indice:03d}", descripcion=f"Producto {indice}")

    salida = BuscarProductos().ejecutar(
        {"texto": "Producto", "limite": 3}, contexto_admin
    )

    assert len(salida["datos"]["productos"]) == 3
    assert salida["datos"]["hay_mas"] is True


def test_oculta_precios_sin_el_permiso_de_precios():
    usuario = UserFactory()
    usuario.user_permissions.add(
        Permission.objects.get(
            codename="view_producto", content_type__app_label="inventory"
        )
    )
    contexto = McpExecutionContext(
        usuario=usuario,
        empresa_id=1,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
        jti="j-1",
    )
    ProductoFactory(codigo="P001", descripcion="Coca Cola 350ml")

    salida = BuscarProductos().ejecutar({"texto": "coca"}, contexto)

    assert "precio" not in salida["datos"]["productos"][0]
    assert salida["datos"]["precios_ocultos"] is True


def test_falla_sin_el_permiso_de_ver_productos():
    contexto = McpExecutionContext(
        usuario=UserFactory(),
        empresa_id=1,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
        jti="j-1",
    )

    with pytest.raises(ErrorPermisoFaltante):
        BuscarProductos().ejecutar({"texto": "coca"}, contexto)
