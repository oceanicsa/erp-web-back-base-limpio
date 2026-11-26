"""
Smoke del endpoint /mcp-oceanic/.
"""

import json

import pytest
from django.test import Client

pytestmark = pytest.mark.django_db


def test_server_discover_sin_token_rechaza_o_anonimo():
    client = Client()
    cuerpo = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "server/discover",
        "params": {"_meta": {"protocolVersion": "2026-07-28"}},
    }
    respuesta = client.post(
        "/mcp-oceanic/",
        data=json.dumps(cuerpo),
        content_type="application/json",
        HTTP_MCP_PROTOCOL_VERSION="2026-07-28",
        HTTP_MCP_METHOD="server/discover",
    )
    assert respuesta.status_code in (401, 200)
