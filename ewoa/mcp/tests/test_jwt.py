import datetime as dt

import pytest

from ewoa.mcp.oauth.jwt import (
    TokenInvalido,
    emitir_access_token,
    verificar_access_token,
)


@pytest.fixture(autouse=True)
def _claves(settings):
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


def test_el_token_emitido_se_verifica_y_conserva_los_claims():
    token = emitir_access_token(
        usuario_id=7,
        empresa_id=42,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
    )

    claims = verificar_access_token(token)

    assert claims["sub"] == "7"
    assert claims["empresa_id"] == 42
    assert claims["scope"] == "erp:productos:read"
    assert claims["aud"] == "https://mcp.example.com/mcp"
    assert claims["iss"] == "https://auth.example.com"
    assert claims["jti"]


def test_rechaza_un_token_con_audiencia_ajena(settings):
    token = emitir_access_token(
        usuario_id=7,
        empresa_id=42,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
    )
    settings.MCP_RESOURCE_URL = "https://otro-servidor.example.com/mcp"

    with pytest.raises(TokenInvalido):
        verificar_access_token(token)


def test_rechaza_un_token_vencido():
    token = emitir_access_token(
        usuario_id=7,
        empresa_id=42,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
        vigencia=dt.timedelta(seconds=-1),
    )

    with pytest.raises(TokenInvalido):
        verificar_access_token(token)


def test_rechaza_basura():
    with pytest.raises(TokenInvalido):
        verificar_access_token("esto-no-es-un-token")
