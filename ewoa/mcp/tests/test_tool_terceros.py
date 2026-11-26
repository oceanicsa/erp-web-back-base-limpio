import pytest
from django.contrib.auth.models import Permission

from ewoa.common.tests.factories import TerceroFactory
from ewoa.mcp.context.ejecucion import McpExecutionContext
from ewoa.mcp.protocol.errores import ErrorPermisoFaltante
from ewoa.mcp.tools.terceros import BuscarTerceros
from ewoa.users.tests.factories import AdminFactory, UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def contexto_admin():
    admin = AdminFactory()
    return McpExecutionContext(
        usuario=admin,
        empresa_id=getattr(admin, "empresa_id", 1) or 1,
        client_id="abc",
        scopes=frozenset({"erp:terceros:read"}),
        jti="j-1",
    )


def test_encuentra_por_identificacion(contexto_admin):
    TerceroFactory(identificacion="900123456", descripcion="Cliente Alfa")

    salida = BuscarTerceros().ejecutar({"texto": "900123"}, contexto_admin)

    assert len(salida["datos"]["terceros"]) == 1
    assert salida["datos"]["terceros"][0]["identificacion"] == "900123456"


def test_filtra_solo_clientes(contexto_admin):
    cliente = TerceroFactory(
        nombre_1="Cliente",
        nombre_2="",
        apellido_1="Uno",
        apellido_2="",
        descripcion="Cliente Uno",
        es_cliente=True,
        es_proveedor=False,
    )
    TerceroFactory(
        nombre_1="Proveedor",
        nombre_2="",
        apellido_1="Dos",
        apellido_2="",
        descripcion="Proveedor Dos",
        es_cliente=False,
        es_proveedor=True,
    )

    salida = BuscarTerceros().ejecutar(
        {"texto": "Cliente", "tipo": "cliente"}, contexto_admin
    )

    assert len(salida["datos"]["terceros"]) == 1
    assert salida["datos"]["terceros"][0]["razon_social"] == cliente.descripcion


def test_falla_sin_permiso_ver_terceros():
    contexto = McpExecutionContext(
        usuario=UserFactory(),
        empresa_id=1,
        client_id="abc",
        scopes=frozenset({"erp:terceros:read"}),
        jti="j-1",
    )

    with pytest.raises(ErrorPermisoFaltante):
        BuscarTerceros().ejecutar({"texto": "alfa"}, contexto)


def test_respeta_limite(contexto_admin):
    for indice in range(5):
        TerceroFactory(
            nombre_1="Tercero",
            nombre_2="MCP",
            apellido_1=f"N{indice}",
            apellido_2="",
            descripcion=f"Tercero MCP {indice}",
        )

    salida = BuscarTerceros().ejecutar({"texto": "MCP", "limite": 2}, contexto_admin)

    assert len(salida["datos"]["terceros"]) == 2
    assert salida["datos"]["hay_mas"] is True
