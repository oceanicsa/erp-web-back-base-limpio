import base64
import hashlib
import json

import pytest
from django.core.cache import cache
from django.test import Client

from ewoa.mcp.models import McpClient, McpConexion
from ewoa.mcp.oauth.autorizacion import PREFIJO_CACHE_CODIGO
from ewoa.mcp.oauth.jwt import verificar_access_token
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

VERIFICADOR = "verificador-de-prueba-con-longitud-suficiente-1234567890"


def _desafio(verificador: str) -> str:
    resumen = hashlib.sha256(verificador.encode("ascii")).digest()
    return base64.urlsafe_b64encode(resumen).decode("ascii").rstrip("=")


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


@pytest.fixture
def concesion():
    usuario = UserFactory()
    cliente = McpClient.objects.create(
        client_id="cliente-prueba",
        nombre="ChatGPT",
        redirect_uris="https://chatgpt.com/callback",
        application_type="web",
    )
    codigo = "codigo-de-prueba"
    cache.set(
        f"{PREFIJO_CACHE_CODIGO}{codigo}",
        {
            "usuario_id": usuario.id,
            "client_id": cliente.client_id,
            "empresa_id": 42,
            "scopes": ["erp:productos:read"],
            "code_challenge": _desafio(VERIFICADOR),
            "redirect_uri": "https://chatgpt.com/callback",
            "resource": "https://mcp.example.com/mcp",
        },
        timeout=60,
    )
    return usuario, cliente, codigo


def test_canje_valido_devuelve_access_token_con_la_empresa(concesion):
    usuario, cliente, codigo = concesion

    respuesta = Client().post(
        "/oauth/token",
        {
            "grant_type": "authorization_code",
            "code": codigo,
            "client_id": cliente.client_id,
            "redirect_uri": "https://chatgpt.com/callback",
            "code_verifier": VERIFICADOR,
            "resource": "https://mcp.example.com/mcp",
        },
    )

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["token_type"] == "Bearer"
    assert cuerpo["expires_in"] == 900

    claims = verificar_access_token(cuerpo["access_token"])
    assert claims["empresa_id"] == 42
    assert claims["sub"] == str(usuario.id)


def test_canje_acepta_cuerpo_json(concesion):
    usuario, cliente, codigo = concesion

    respuesta = Client().post(
        "/oauth/token",
        data=json.dumps(
            {
                "grant_type": "authorization_code",
                "code": codigo,
                "client_id": cliente.client_id,
                "redirect_uri": "https://chatgpt.com/callback",
                "code_verifier": VERIFICADOR,
                "resource": "https://mcp.example.com/mcp",
            }
        ),
        content_type="application/json",
    )

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["resource"] == "https://mcp.example.com/mcp"
    assert verificar_access_token(cuerpo["access_token"])["sub"] == str(usuario.id)


def test_canje_valido_registra_la_conexion(concesion):
    usuario, cliente, codigo = concesion

    Client().post(
        "/oauth/token",
        {
            "grant_type": "authorization_code",
            "code": codigo,
            "client_id": cliente.client_id,
            "redirect_uri": "https://chatgpt.com/callback",
            "code_verifier": VERIFICADOR,
        },
    )

    conexion = McpConexion.objects.get(usuario=usuario, cliente=cliente)
    assert conexion.empresa_id == 42
    assert conexion.esta_activa


def test_verificador_incorrecto_es_rechazado(concesion):
    _, cliente, codigo = concesion

    respuesta = Client().post(
        "/oauth/token",
        {
            "grant_type": "authorization_code",
            "code": codigo,
            "client_id": cliente.client_id,
            "redirect_uri": "https://chatgpt.com/callback",
            "code_verifier": "verificador-equivocado-pero-largo-1234567890",
        },
    )

    assert respuesta.status_code == 400
    assert respuesta.json()["error"] == "invalid_grant"


def test_el_codigo_solo_se_puede_canjear_una_vez(concesion):
    _, cliente, codigo = concesion
    datos = {
        "grant_type": "authorization_code",
        "code": codigo,
        "client_id": cliente.client_id,
        "redirect_uri": "https://chatgpt.com/callback",
        "code_verifier": VERIFICADOR,
    }
    client = Client()

    assert client.post("/oauth/token", datos).status_code == 200
    assert client.post("/oauth/token", datos).status_code == 400


def test_resource_ajeno_es_rechazado(concesion):
    _, cliente, codigo = concesion

    respuesta = Client().post(
        "/oauth/token",
        {
            "grant_type": "authorization_code",
            "code": codigo,
            "client_id": cliente.client_id,
            "redirect_uri": "https://chatgpt.com/callback",
            "code_verifier": VERIFICADOR,
            "resource": "https://otro.example/mcp",
        },
    )

    assert respuesta.status_code == 400
    assert respuesta.json()["error"] == "invalid_target"


def test_el_canje_inicial_tambien_devuelve_refresh_token(concesion):
    _, cliente, codigo = concesion

    respuesta = Client().post(
        "/oauth/token",
        {
            "grant_type": "authorization_code",
            "code": codigo,
            "client_id": cliente.client_id,
            "redirect_uri": "https://chatgpt.com/callback",
            "code_verifier": VERIFICADOR,
        },
    )

    assert respuesta.json()["refresh_token"]


def test_grant_refresh_token_devuelve_un_access_token_nuevo(concesion):
    _, cliente, codigo = concesion
    client = Client()
    primera = client.post(
        "/oauth/token",
        {
            "grant_type": "authorization_code",
            "code": codigo,
            "client_id": cliente.client_id,
            "redirect_uri": "https://chatgpt.com/callback",
            "code_verifier": VERIFICADOR,
        },
    ).json()

    segunda = client.post(
        "/oauth/token",
        {
            "grant_type": "refresh_token",
            "refresh_token": primera["refresh_token"],
            "client_id": cliente.client_id,
        },
    )

    assert segunda.status_code == 200
    cuerpo = segunda.json()
    assert cuerpo["access_token"] != primera["access_token"]
    assert cuerpo["refresh_token"] != primera["refresh_token"]


def test_reusar_el_refresh_token_devuelve_invalid_grant(concesion):
    _, cliente, codigo = concesion
    client = Client()
    primera = client.post(
        "/oauth/token",
        {
            "grant_type": "authorization_code",
            "code": codigo,
            "client_id": cliente.client_id,
            "redirect_uri": "https://chatgpt.com/callback",
            "code_verifier": VERIFICADOR,
        },
    ).json()
    datos = {
        "grant_type": "refresh_token",
        "refresh_token": primera["refresh_token"],
        "client_id": cliente.client_id,
    }

    assert client.post("/oauth/token", datos).status_code == 200
    assert client.post("/oauth/token", datos).status_code == 400
