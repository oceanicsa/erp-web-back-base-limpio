"""El tenant vive en el token y no en los parámetros.

Estas pruebas verifican que ningún camino de entrada permite que una conexión
autorizada para una empresa lea datos de otra.
"""

import pytest

from ewoa.core.middleware import get_current_db_name, get_current_empresa
from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.mcp.models import McpClient, McpConexion
from ewoa.mcp.protocol.errores import ErrorMcp
from ewoa.mcp.security.scopes import construir_contexto
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _conexion_activa(
    usuario, *, client_id="abc", empresa_id=None, scopes="erp:productos:read"
):
    empresa_id = empresa_id if empresa_id is not None else usuario.empresa_id
    cliente = McpClient.objects.create(
        client_id=client_id,
        nombre="Cliente prueba",
        redirect_uris="https://example.com/callback",
        application_type="web",
    )
    return McpConexion.objects.create(
        usuario=usuario,
        cliente=cliente,
        empresa_id=empresa_id,
        scopes=scopes,
    )


def test_construir_contexto_enruta_el_orm_al_tenant_del_token():
    empresa = SuscriptorEmpresaFactory()
    usuario = UserFactory(empresa_id=empresa.id)
    _conexion_activa(usuario, empresa_id=empresa.id)
    claims = {
        "sub": str(usuario.id),
        "empresa_id": empresa.id,
        "scope": "erp:productos:read",
        "jti": "j-tenant",
        "client_id": "abc",
    }

    construir_contexto(claims)

    assert get_current_db_name() == f"empresa_{empresa.id}"
    assert get_current_empresa() is not None
    assert get_current_empresa().id == empresa.id


def test_rechaza_un_token_cuya_empresa_no_es_la_del_usuario():
    usuario = UserFactory()
    claims = {
        "sub": str(usuario.id),
        "empresa_id": (usuario.empresa_id or 0) + 999,
        "scope": "erp:productos:read",
        "jti": "j-1",
        "client_id": "abc",
    }

    with pytest.raises(ErrorMcp):
        construir_contexto(claims)


def test_rechaza_un_token_de_usuario_desactivado():
    usuario = UserFactory(is_active=False)
    claims = {
        "sub": str(usuario.id),
        "empresa_id": usuario.empresa_id,
        "scope": "erp:productos:read",
        "jti": "j-1",
        "client_id": "abc",
    }

    with pytest.raises(ErrorMcp):
        construir_contexto(claims)


def test_ningun_tool_acepta_empresa_como_parametro():
    """La empresa no puede ser influenciable desde el prompt."""
    from ewoa.mcp.registry import tools as registro

    for tool in registro.listar_para(
        frozenset(
            {
                "erp:productos:read",
                "erp:terceros:read",
                "erp:movimientos:read",
                "erp:cartera:read",
            }
        )
    ):
        propiedades = tool.esquema_entrada.get("properties", {})
        assert "empresa_id" not in propiedades, (
            f"El tool '{tool.nombre}' expone 'empresa_id' como parámetro; "
            "el tenant debe venir solo del token."
        )
        assert (
            "empresa" not in propiedades
        ), f"El tool '{tool.nombre}' expone 'empresa' como parámetro."
