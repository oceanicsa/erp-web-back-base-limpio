import pytest

from ewoa.mcp.context.ejecucion import McpExecutionContext
from ewoa.mcp.protocol.errores import ErrorPermisoFaltante, ErrorScopeFaltante
from ewoa.users.tests.factories import AdminFactory, UserFactory

pytestmark = pytest.mark.django_db


def test_el_contexto_expone_los_scopes_del_token():
    usuario = UserFactory()
    contexto = McpExecutionContext(
        usuario=usuario,
        empresa_id=42,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
        jti="j-1",
    )

    assert contexto.scopes == frozenset({"erp:productos:read"})


def test_exigir_scope_pasa_cuando_esta_concedido():
    usuario = UserFactory()
    contexto = McpExecutionContext(
        usuario=usuario,
        empresa_id=42,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
        jti="j-1",
    )

    contexto.exigir_scope("erp:productos:read")


def test_exigir_scope_falla_cuando_no_esta_concedido():
    usuario = UserFactory()
    contexto = McpExecutionContext(
        usuario=usuario,
        empresa_id=42,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
        jti="j-1",
    )

    with pytest.raises(ErrorScopeFaltante):
        contexto.exigir_scope("erp:cartera:read")


def test_exigir_permiso_falla_para_usuario_sin_el_permiso():
    usuario = UserFactory()
    contexto = McpExecutionContext(
        usuario=usuario,
        empresa_id=42,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
        jti="j-1",
    )

    with pytest.raises(ErrorPermisoFaltante):
        contexto.exigir_permiso("inventory.view_producto")


def test_exigir_permiso_pasa_para_un_administrador():
    contexto = McpExecutionContext(
        usuario=AdminFactory(),
        empresa_id=42,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
        jti="j-1",
    )

    contexto.exigir_permiso("inventory.view_producto")


def test_tiene_permiso_no_lanza_y_devuelve_booleano():
    usuario = UserFactory()
    contexto = McpExecutionContext(
        usuario=usuario,
        empresa_id=42,
        client_id="abc",
        scopes=frozenset(),
        jti="j-1",
    )

    assert contexto.tiene_permiso("inventory.view_producto_precios") is False
