import json

import pytest
from django.test import Client

from ewoa.mcp.models import McpClient

pytestmark = pytest.mark.django_db


def _registrar(cuerpo):
    return Client().post(
        "/oauth/register",
        data=json.dumps(cuerpo),
        content_type="application/json",
    )


def test_registro_crea_el_cliente_y_devuelve_client_id():
    respuesta = _registrar(
        {
            "client_name": "ChatGPT",
            "redirect_uris": ["https://chatgpt.com/connector_platform_oauth_redirect"],
            "application_type": "web",
            "grant_types": ["authorization_code", "refresh_token"],
        }
    )

    assert respuesta.status_code == 201
    cuerpo = respuesta.json()
    assert cuerpo["client_id"]
    assert cuerpo["client_name"] == "ChatGPT"
    assert McpClient.objects.filter(client_id=cuerpo["client_id"]).exists()


def test_registro_acepta_application_type_native_con_redirect_localhost():
    respuesta = _registrar(
        {
            "client_name": "Cliente de escritorio",
            "redirect_uris": ["http://localhost:33418/callback"],
            "application_type": "native",
        }
    )

    assert respuesta.status_code == 201


def test_registro_rechaza_redirect_http_para_cliente_web():
    respuesta = _registrar(
        {
            "client_name": "Inseguro",
            "redirect_uris": ["http://inseguro.example/callback"],
            "application_type": "web",
        }
    )

    assert respuesta.status_code == 400
    assert respuesta.json()["error"] == "invalid_redirect_uri"


def test_registro_exige_al_menos_una_redirect_uri():
    respuesta = _registrar({"client_name": "Sin redirect", "redirect_uris": []})

    assert respuesta.status_code == 400
    assert respuesta.json()["error"] == "invalid_client_metadata"
