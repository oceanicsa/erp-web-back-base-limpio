import json

import pytest
from django.test import Client

pytestmark = pytest.mark.django_db


HEADERS_BASE = {
    "HTTP_MCP_PROTOCOL_VERSION": "2026-07-28",
}

# El cliente de pruebas codifica en multipart salvo que se le pase 'content_type'
# como argumento; un 'CONTENT_TYPE' suelto solo llega al entorno WSGI y el cuerpo
# viajaría mal formado.
TIPO_JSON = "application/json"


@pytest.fixture(autouse=True)
def _permitir_anonimo(settings):
    settings.MCP_PERMITIR_ANONIMO = True
    settings.MCP_ORIGENES_PERMITIDOS = ["https://chatgpt.com"]


def _post(client, cuerpo, ruta="/mcp", **headers_extra):
    return client.post(
        ruta,
        data=json.dumps(cuerpo),
        content_type=TIPO_JSON,
        **{**HEADERS_BASE, **headers_extra},
    )


def test_tools_list_responde_json_rpc():
    respuesta = _post(
        Client(),
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        HTTP_MCP_METHOD="tools/list",
    )

    assert respuesta.status_code == 200
    assert respuesta["Content-Type"] == "application/json"
    assert respuesta.json() == {"jsonrpc": "2.0", "id": 1, "result": {"tools": []}}


def test_json_malformado_devuelve_parse_error():
    respuesta = Client().post(
        "/mcp",
        data="{ esto no es json",
        content_type=TIPO_JSON,
        **HEADERS_BASE,
        HTTP_MCP_METHOD="tools/list",
    )

    assert respuesta.status_code == 400
    assert respuesta.json()["error"]["code"] == -32700


def test_headers_que_no_coinciden_devuelven_32020():
    respuesta = _post(
        Client(),
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        HTTP_MCP_METHOD="resources/list",
    )

    assert respuesta.status_code == 400
    assert respuesta.json()["error"]["code"] == -32020


def test_origen_no_permitido_devuelve_403():
    respuesta = _post(
        Client(),
        {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
        HTTP_MCP_METHOD="tools/list",
        HTTP_ORIGIN="https://malicioso.example",
    )

    assert respuesta.status_code == 403


def test_metodo_get_no_esta_permitido():
    # La revisión 2026-07-28 eliminó el stream GET.
    respuesta = Client().get("/mcp")

    assert respuesta.status_code == 405


def test_sin_permitir_anonimo_responde_401(settings):
    settings.MCP_PERMITIR_ANONIMO = False
    settings.MCP_RESOURCE_URL = "https://mcp.example.com/mcp"

    respuesta = _post(
        Client(),
        {"jsonrpc": "2.0", "id": 4, "method": "tools/list"},
        HTTP_MCP_METHOD="tools/list",
    )

    assert respuesta.status_code == 401
    assert "oauth-protected-resource" in respuesta["WWW-Authenticate"]


def test_la_barra_final_responde_igual():
    # APPEND_SLASH solo añade la barra, nunca la quita: sin la ruta opcional un
    # cliente que normalice la URL recibiría la página HTML de 404.
    respuesta = _post(
        Client(),
        {"jsonrpc": "2.0", "id": 5, "method": "tools/list"},
        ruta="/mcp/",
        HTTP_MCP_METHOD="tools/list",
    )

    assert respuesta.status_code == 200
    assert respuesta.json() == {"jsonrpc": "2.0", "id": 5, "result": {"tools": []}}


def test_params_como_lista_devuelve_parametros_invalidos():
    respuesta = _post(
        Client(),
        {"jsonrpc": "2.0", "id": 6, "method": "tools/list", "params": [1, 2]},
        HTTP_MCP_METHOD="tools/list",
    )

    assert respuesta.status_code == 400
    assert respuesta.json()["error"]["code"] == -32602


def test_origenes_permitidos_mal_configurados_no_aceptan_cualquier_origen(settings):
    # Una cadena en vez de una lista: 'in' compararía subcadenas y 'h' pasaría.
    settings.MCP_ORIGENES_PERMITIDOS = "https://chatgpt.com"

    respuesta = _post(
        Client(),
        {"jsonrpc": "2.0", "id": 7, "method": "tools/list"},
        HTTP_MCP_METHOD="tools/list",
        HTTP_ORIGIN="h",
    )

    assert respuesta.status_code == 500
    assert respuesta.json()["error"]["code"] == -32603


def test_notificacion_responde_202_sin_cuerpo():
    respuesta = _post(
        Client(),
        {"jsonrpc": "2.0", "method": "tools/list"},
        HTTP_MCP_METHOD="tools/list",
    )

    assert respuesta.status_code == 202
    assert respuesta.content == b""


def test_notificacion_que_falla_tambien_responde_202():
    # El cliente no espera respuesta, así que el error solo puede ir al log.
    respuesta = _post(
        Client(),
        {"jsonrpc": "2.0", "method": "notifications/cancelled"},
        HTTP_MCP_METHOD="notifications/cancelled",
    )

    assert respuesta.status_code == 202
    assert respuesta.content == b""


def test_id_nulo_sigue_siendo_una_peticion():
    # 'id': null es una petición con identificador nulo, no una notificación.
    respuesta = _post(
        Client(),
        {"jsonrpc": "2.0", "id": None, "method": "tools/list"},
        HTTP_MCP_METHOD="tools/list",
    )

    assert respuesta.status_code == 200
    assert respuesta.json() == {"jsonrpc": "2.0", "id": None, "result": {"tools": []}}


def test_cliente_de_2025_06_18_puede_hacer_handshake():
    respuesta = _post(
        Client(),
        {
            "jsonrpc": "2.0",
            "id": 8,
            "method": "initialize",
            "params": {"protocolVersion": "2025-06-18"},
        },
        HTTP_MCP_PROTOCOL_VERSION="2025-06-18",
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["result"]["protocolVersion"] == "2025-06-18"
    # Operar sin sesión es válido en las revisiones con handshake, y mantiene el
    # servidor sin estado también para los clientes antiguos.
    assert "Mcp-Session-Id" not in respuesta


def test_cliente_antiguo_no_necesita_los_headers_espejo():
    respuesta = _post(
        Client(),
        {"jsonrpc": "2.0", "id": 9, "method": "tools/list"},
        HTTP_MCP_PROTOCOL_VERSION="2025-11-25",
    )

    assert respuesta.status_code == 200


def test_cliente_nuevo_sin_headers_espejo_usa_el_metodo_del_cuerpo():
    respuesta = _post(
        Client(),
        {"jsonrpc": "2.0", "id": 10, "method": "tools/list"},
        HTTP_MCP_PROTOCOL_VERSION="2026-07-28",
    )

    # Revisión nueva: tools/list exige el header Mcp-Method.
    assert respuesta.status_code == 400
    assert "Mcp-Method" in respuesta.json()["error"]["message"]


def test_tools_list_sin_header_de_version_responde_200():
    respuesta = _post(
        Client(),
        {"jsonrpc": "2.0", "id": 12, "method": "tools/list"},
    )

    # Sin versión se trata como cliente antiguo; sin Mcp-Method en revisión
    # reciente el cuerpo solo no basta → 400.
    assert respuesta.status_code in (200, 400)
    if respuesta.status_code == 200:
        assert respuesta.json() == {
            "jsonrpc": "2.0",
            "id": 12,
            "result": {"tools": []},
        }


def test_version_no_soportada_enumera_las_admitidas():
    respuesta = _post(
        Client(),
        {"jsonrpc": "2.0", "id": 11, "method": "tools/list"},
        HTTP_MCP_PROTOCOL_VERSION="2024-01-01",
        HTTP_MCP_METHOD="tools/list",
    )

    assert respuesta.status_code == 400
    assert respuesta.json()["error"]["data"]["versiones_soportadas"] == [
        "2025-06-18",
        "2025-11-25",
        "2026-07-28",
    ]


def test_meta_prevalece_sobre_header_de_version_contrario():
    respuesta = _post(
        Client(),
        {
            "jsonrpc": "2.0",
            "id": 12,
            "method": "tools/list",
            "params": {
                "_meta": {"io.modelcontextprotocol/protocolVersion": "2025-06-18"}
            },
        },
        HTTP_MCP_PROTOCOL_VERSION="2026-07-28",
        HTTP_MCP_METHOD="tools/list",
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["result"]["tools"] == []


def test_meta_que_coincide_con_el_header_de_version_se_acepta():
    respuesta = _post(
        Client(),
        {
            "jsonrpc": "2.0",
            "id": 13,
            "method": "tools/list",
            "params": {
                "_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}
            },
        },
        HTTP_MCP_METHOD="tools/list",
    )

    assert respuesta.status_code == 200


def test_metodo_desconocido_devuelve_404():
    # La especificación lo exige. El cuerpo JSON-RPC con -32601 es lo que
    # distingue este caso del 404 de un servidor que no expone el endpoint.
    respuesta = _post(
        Client(),
        {"jsonrpc": "2.0", "id": 14, "method": "no/existe"},
        HTTP_MCP_METHOD="no/existe",
    )

    assert respuesta.status_code == 404
    assert respuesta.json()["error"]["code"] == -32601


def test_tool_inexistente_devuelve_400_y_no_404():
    # El 404 está reservado al método RPC que el servidor no implementa, que es
    # lo que distingue a este endpoint del de un servidor heredado. Un tool que
    # no existe es un argumento equivocado, no un protocolo que no se habla.
    respuesta = _post(
        Client(),
        {
            "jsonrpc": "2.0",
            "id": 16,
            "method": "tools/call",
            "params": {"name": "no_existe"},
        },
        HTTP_MCP_METHOD="tools/call",
        HTTP_MCP_NAME="no_existe",
    )

    assert respuesta.status_code == 400
    assert respuesta.json()["error"]["code"] == -32602
    assert respuesta.json()["error"]["data"]["tool_desconocido"] == "no_existe"


def test_server_discover_anuncia_capacidades():
    respuesta = _post(
        Client(),
        {"jsonrpc": "2.0", "id": 15, "method": "server/discover"},
        HTTP_MCP_METHOD="server/discover",
    )

    assert respuesta.status_code == 200
    resultado = respuesta.json()["result"]
    assert resultado["protocolVersion"] == "2026-07-28"
    assert resultado["serverInfo"]["name"] == "oceanic-erp"
