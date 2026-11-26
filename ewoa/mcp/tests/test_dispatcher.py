from typing import Any

import pytest

from ewoa.mcp.constants import PROTOCOL_VERSION
from ewoa.mcp.protocol.dispatcher import despachar
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.mcp.registry import tools as registro_tools
from ewoa.mcp.tools.base import McpTool


class _ContextoFalso:
    """Sustituto del contexto de ejecución; en Fase 0 aún no hay usuario."""

    scopes = frozenset()
    empresa_nombre = "Empresa de prueba"


class _ToolFalso(McpTool):
    nombre = "tool_de_prueba"
    descripcion = "Tool mínimo para ejercitar el registro."
    esquema_entrada: dict[str, Any] = {"type": "object", "properties": {}}
    scope_requerido = "erp:productos:read"

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        return {"datos": {}, "resumen": "sin datos"}


@pytest.fixture(autouse=True)
def _registro_aislado():
    """El catálogo es estado de módulo: lo que registre un test vería el siguiente.

    Se restaura el contenido previo en vez de dejarlo vacío, porque en Fase 1 los
    tools se registran al importar y otros módulos de prueba cuentan con ellos.
    """
    from ewoa.mcp.registry import resources as registro_resources

    original_tools = dict(registro_tools._TOOLS)
    original_resources = dict(registro_resources._RESOURCES)
    registro_tools._TOOLS.clear()
    registro_resources._RESOURCES.clear()
    yield
    registro_tools._TOOLS.clear()
    registro_resources._RESOURCES.clear()
    registro_tools._TOOLS.update(original_tools)
    registro_resources._RESOURCES.update(original_resources)


def test_tools_list_devuelve_lista_de_tools():
    resultado = despachar("tools/list", {}, _ContextoFalso())

    assert "tools" in resultado
    assert isinstance(resultado["tools"], list)


def test_resources_list_devuelve_lista_de_resources():
    class _RecursoFalso:
        uri = "erp://prueba"
        nombre = "Prueba"
        descripcion = "Resource de prueba"
        mime_type = "application/json"
        scope_requerido = "erp:productos:read"
        permisos_requeridos = ()

        def scopes_necesarios(self):
            return ("erp:productos:read",)

        def a_declaracion(self):
            return {
                "uri": self.uri,
                "name": self.nombre,
                "description": self.descripcion,
            }

    from ewoa.mcp.registry import resources as registro_resources

    registro_resources.registrar(_RecursoFalso())
    contexto = _ContextoFalso()
    contexto.scopes = frozenset({"erp:productos:read"})

    resultado = despachar("resources/list", {}, contexto)

    assert len(resultado["resources"]) == 1
    assert resultado["resources"][0]["uri"] == "erp://prueba"


def test_prompts_list_devuelve_lista_de_prompts():
    resultado = despachar("prompts/list", {}, _ContextoFalso())

    assert resultado["prompts"] == []


def test_metodo_desconocido_lanza_error():
    with pytest.raises(ErrorMcp) as exc:
        despachar("metodo/inexistente", {}, _ContextoFalso())

    assert exc.value.codigo == CodigoError.METODO_NO_ENCONTRADO


def test_tools_call_de_tool_inexistente_es_un_parametro_invalido():
    # El método RPC 'tools/call' sí existe; lo que no existe es el valor de
    # 'params.name'. Con -32601 saldría un 404, que le diría al cliente que el
    # endpoint no habla su protocolo en vez de que se equivocó de argumento.
    with pytest.raises(ErrorMcp) as exc:
        despachar("tools/call", {"name": "no_existe"}, _ContextoFalso())

    assert exc.value.codigo == CodigoError.PARAMETROS_INVALIDOS
    assert exc.value.datos["tool_desconocido"] == "no_existe"


def test_registrar_dos_tools_con_el_mismo_nombre_falla():
    # El registro es idempotente: un segundo alta con el mismo nombre se ignora.
    registro_tools.registrar(_ToolFalso())
    registro_tools.registrar(_ToolFalso())

    assert registro_tools.obtener(_ToolFalso().nombre) is not None


def test_listar_para_rechaza_los_scopes_como_cadena():
    registro_tools.registrar(_ToolFalso())

    # Con una cadena, 'in' compararía subcadenas y este scope se daría por
    # concedido aunque el token solo mencione otro que lo contenga.
    with pytest.raises(TypeError):
        registro_tools.listar_para("erp:productos:read,erp:terceros:read")


def test_listar_para_solo_devuelve_los_tools_con_scope_concedido():
    registro_tools.registrar(_ToolFalso())

    assert registro_tools.listar_para(frozenset()) == []
    assert len(registro_tools.listar_para(frozenset({"erp:productos:read"}))) == 1


class _ToolDobleScope(McpTool):
    nombre = "tool_doble_scope"
    descripcion = "Tool que exige dos scopes."
    esquema_entrada: dict[str, Any] = {"type": "object", "properties": {}}
    scope_requerido = "erp:cartera:read"
    scopes_requeridos = ("erp:cartera:read", "erp:terceros:read")

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        return {"datos": {}, "resumen": "ok"}


def test_listar_para_exige_todos_los_scopes_del_tool():
    registro_tools.registrar(_ToolDobleScope())

    assert registro_tools.listar_para(frozenset({"erp:cartera:read"})) == []
    assert (
        len(
            registro_tools.listar_para(
                frozenset({"erp:cartera:read", "erp:terceros:read"})
            )
        )
        == 1
    )


def test_initialize_responde_con_la_version_que_pide_el_cliente_antiguo():
    resultado = despachar(
        "initialize", {"protocolVersion": "2025-06-18"}, _ContextoFalso()
    )

    assert resultado["protocolVersion"] == "2025-06-18"
    assert resultado["serverInfo"]["name"] == "oceanic-erp"
    assert resultado["capabilities"]["tools"] == {"listChanged": False}


def test_initialize_sin_version_responde_con_la_nativa():
    resultado = despachar("initialize", {}, _ContextoFalso())

    assert resultado["protocolVersion"] == PROTOCOL_VERSION


def test_initialize_con_una_revision_desconocida_falla():
    with pytest.raises(ErrorMcp) as exc:
        despachar("initialize", {"protocolVersion": "1999-01-01"}, _ContextoFalso())

    assert exc.value.codigo == CodigoError.PETICION_INVALIDA
    assert exc.value.datos["versiones_soportadas"]


def test_notifications_initialized_no_devuelve_datos():
    assert despachar("notifications/initialized", {}, _ContextoFalso()) == {}


def test_server_discover_anuncia_la_version_nativa_y_las_capacidades():
    resultado = despachar("server/discover", {}, _ContextoFalso())

    assert resultado["protocolVersion"] == PROTOCOL_VERSION
    assert resultado["serverInfo"]["name"] == "oceanic-erp"
    assert resultado["capabilities"]["prompts"] == {"listChanged": False}
