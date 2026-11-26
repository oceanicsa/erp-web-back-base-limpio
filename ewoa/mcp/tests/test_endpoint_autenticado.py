import json

import pytest
from django.test import Client

from ewoa.mcp.oauth.jwt import emitir_access_token
from ewoa.mcp.oauth.revocacion import revocar_jti, verificar_access_token
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _config(settings):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    privada = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    settings.MCP_JWT_PRIVATE_KEY = privada.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()
    settings.MCP_JWT_PUBLIC_KEY = (
        privada.public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode()
    )
    settings.MCP_ISSUER_URL = "https://auth.example.com"
    settings.MCP_RESOURCE_URL = "https://mcp.example.com/mcp"
    settings.MCP_PERMITIR_ANONIMO = False


def _llamar(token=None):
    cabeceras = {
        "HTTP_MCP_PROTOCOL_VERSION": "2026-07-28",
        "HTTP_MCP_METHOD": "tools/list",
        "CONTENT_TYPE": "application/json",
    }
    if token:
        cabeceras["HTTP_AUTHORIZATION"] = f"Bearer {token}"

    return Client().post(
        "/mcp",
        data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}),
        content_type="application/json",
        **cabeceras,
    )


def test_sin_token_responde_401_apuntando_a_la_metadata():
    respuesta = _llamar()

    assert respuesta.status_code == 401
    assert "oauth-protected-resource" in respuesta["WWW-Authenticate"]


def test_token_invalido_responde_401():
    assert _llamar("token-falso").status_code == 401


def test_token_revocado_responde_401():
    usuario = UserFactory()
    token = emitir_access_token(
        usuario_id=usuario.id,
        empresa_id=42,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
    )
    revocar_jti(verificar_access_token(token)["jti"])

    assert _llamar(token).status_code == 401
