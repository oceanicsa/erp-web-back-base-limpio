import pytest
from django.test import Client

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _urls(settings):
    settings.MCP_RESOURCE_URL = "https://mcp.example.com/mcp"
    settings.MCP_ISSUER_URL = "https://auth.example.com"


def test_metadata_de_recurso_protegido_rfc_9728():
    respuesta = Client().get("/.well-known/oauth-protected-resource")

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["resource"] == "https://mcp.example.com/mcp"
    assert cuerpo["authorization_servers"] == ["https://auth.example.com"]
    assert "erp:productos:read" in cuerpo["scopes_supported"]


def test_metadata_de_recurso_protegido_en_ruta_del_recurso():
    respuesta = Client().get("/.well-known/oauth-protected-resource/mcp")

    assert respuesta.status_code == 200
    assert respuesta.json()["resource"] == "https://mcp.example.com/mcp"


def test_metadata_de_authorization_server_en_ruta_del_recurso():
    respuesta = Client().get("/.well-known/oauth-authorization-server/mcp")

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["issuer"] == "https://auth.example.com"
    assert cuerpo["token_endpoint"].endswith("/oauth/token")


def test_metadata_de_authorization_server_rfc_8414():
    respuesta = Client().get("/.well-known/oauth-authorization-server")

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["issuer"] == "https://auth.example.com"
    assert cuerpo["authorization_endpoint"].endswith("/oauth/authorize")
    assert cuerpo["token_endpoint"].endswith("/oauth/token")
    assert cuerpo["registration_endpoint"].endswith("/oauth/register")
    assert cuerpo["code_challenge_methods_supported"] == ["S256"]
    assert cuerpo["grant_types_supported"] == ["authorization_code", "refresh_token"]
    assert cuerpo["authorization_response_iss_parameter_supported"] is True
