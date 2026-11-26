from unittest.mock import patch

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

TOKEN = "token-publico-prueba-32chars-minimo"
URL = f"/api/public/consulta-dian/{TOKEN}/"


@pytest.fixture
def api_public():
    return APIClient()


@override_settings(
    CONSULTA_DIAN_PUBLIC_TOKEN=TOKEN,
    CONSULTA_DIAN_PUBLIC_EMPRESA_ID=15,
)
def test_consulta_dian_public_token_invalido_401(api_public):
    response = api_public.post(
        "/api/public/consulta-dian/otro-token/",
        {"numero": "901555212"},
        format="json",
    )
    assert response.status_code == 401


@override_settings(CONSULTA_DIAN_PUBLIC_TOKEN="", CONSULTA_DIAN_PUBLIC_EMPRESA_ID=15)
def test_consulta_dian_public_sin_config_503(api_public):
    response = api_public.post(URL, {"numero": "901555212"}, format="json")
    assert response.status_code == 503


@override_settings(
    CONSULTA_DIAN_PUBLIC_TOKEN=TOKEN,
    CONSULTA_DIAN_PUBLIC_EMPRESA_ID=15,
)
def test_consulta_dian_public_sin_numero_400(api_public):
    response = api_public.post(URL, {}, format="json")
    assert response.status_code == 400


@override_settings(
    CONSULTA_DIAN_PUBLIC_TOKEN=TOKEN,
    CONSULTA_DIAN_PUBLIC_EMPRESA_ID=15,
)
@patch("ewoa.core.views.consulta_dian_public_views.consultar_datos_tercero_sync_admin")
@patch("ewoa.core.views.consulta_dian_public_views._resolver_tipo_uuid")
def test_consulta_dian_public_ok(mock_tipo, mock_consulta, api_public):
    mock_tipo.return_value = "00000000-0000-4000-8000-000000000001"
    mock_consulta.return_value = {
        "datos_tercero": {"razon_social": "PRUEBA SAS"},
    }
    response = api_public.post(
        URL,
        {"numero": "901555212", "tipo_identificacion_codigo_dian": "31"},
        format="json",
    )
    assert response.status_code == 200
    assert response.json()["success"] is True
    assert response.json()["data"]["razon_social"] == "PRUEBA SAS"
    mock_consulta.assert_called_once_with(15, "901555212", mock_tipo.return_value)
