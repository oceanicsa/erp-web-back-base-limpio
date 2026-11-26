from urllib.parse import parse_qs, urlparse

import pytest
from django.test import Client

from ewoa.mcp.models import McpClient
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

DESAFIO = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


@pytest.fixture
def cliente_oauth():
    return McpClient.objects.create(
        client_id="cliente-prueba",
        nombre="ChatGPT",
        redirect_uris="https://chatgpt.com/callback",
        application_type="web",
    )


@pytest.fixture(autouse=True)
def _urls(settings):
    settings.MCP_ISSUER_URL = "https://auth.example.com"
    settings.MCP_RESOURCE_URL = "https://mcp.example.com/mcp"
    settings.MCP_OAUTH_LOGIN_URL = "https://erp.example.com"


def _parametros(cliente_oauth, **extra):
    base = {
        "response_type": "code",
        "client_id": cliente_oauth.client_id,
        "redirect_uri": "https://chatgpt.com/callback",
        "scope": "erp:productos:read",
        "code_challenge": DESAFIO,
        "code_challenge_method": "S256",
        "state": "xyz",
        "resource": "https://mcp.example.com/mcp",
    }
    base.update(extra)
    return base


def test_usuario_sin_sesion_es_enviado_al_login(cliente_oauth):
    from urllib.parse import unquote

    respuesta = Client().get("/oauth/authorize", _parametros(cliente_oauth))

    assert respuesta.status_code == 302
    ubicacion = respuesta["Location"]
    assert ubicacion.startswith("https://erp.example.com/login?next=")
    assert "/oauth/authorize" in unquote(ubicacion)


def test_usuario_con_sesion_ve_la_pantalla_de_consentimiento(cliente_oauth):
    usuario = UserFactory()
    client = Client()
    client.force_login(usuario)

    respuesta = client.get(
        "/oauth/authorize",
        _parametros(
            cliente_oauth,
            scope="erp:productos:read erp:movimientos:read",
        ),
    )

    assert respuesta.status_code == 200
    contenido = respuesta.content
    assert b"erp:productos:read" in contenido
    assert b"obtener_producto" in contenido
    assert b"Permisos" in contenido
    assert b"Funciones" in contenido


def test_rechaza_cuando_falta_pkce(cliente_oauth):
    usuario = UserFactory()
    client = Client()
    client.force_login(usuario)
    parametros = _parametros(cliente_oauth)
    del parametros["code_challenge"]

    respuesta = client.get("/oauth/authorize", parametros)

    assert respuesta.status_code == 400


def test_rechaza_metodo_de_desafio_distinto_de_s256(cliente_oauth):
    usuario = UserFactory()
    client = Client()
    client.force_login(usuario)

    respuesta = client.get(
        "/oauth/authorize",
        _parametros(cliente_oauth, code_challenge_method="plain"),
    )

    assert respuesta.status_code == 400


def test_rechaza_redirect_uri_no_registrada(cliente_oauth):
    usuario = UserFactory()
    client = Client()
    client.force_login(usuario)

    respuesta = client.get(
        "/oauth/authorize",
        _parametros(cliente_oauth, redirect_uri="https://atacante.example/callback"),
    )

    assert respuesta.status_code == 400


def test_aceptar_redirige_con_codigo_state_e_iss(cliente_oauth):
    from ewoa.core.tests.factories import SuscriptorEmpresaFactory

    empresa = SuscriptorEmpresaFactory()
    usuario = UserFactory(empresa_id=empresa.id)
    client = Client()
    client.force_login(usuario)

    respuesta = client.post(
        "/oauth/authorize",
        {
            **_parametros(cliente_oauth),
            "decision": "aceptar",
            "empresa_id": str(empresa.id),
        },
    )

    assert respuesta.status_code == 302
    consulta = parse_qs(urlparse(respuesta["Location"]).query)
    assert consulta["state"] == ["xyz"]
    assert consulta["iss"] == ["https://auth.example.com"]
    assert consulta["code"]


def test_rechazar_redirige_con_access_denied(cliente_oauth):
    usuario = UserFactory()
    client = Client()
    client.force_login(usuario)

    respuesta = client.post(
        "/oauth/authorize",
        {**_parametros(cliente_oauth), "decision": "rechazar"},
    )

    consulta = parse_qs(urlparse(respuesta["Location"]).query)
    assert consulta["error"] == ["access_denied"]
