"""
Tests API tenant empresa/cobro-moneda (proxy admin-back).
"""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
import requests
from rest_framework.test import APIClient

from ewoa.core.errors.admin_api import AdminApiConfigurationError
from ewoa.core.serializers.empresa_cobro_moneda_serializers import (
    EmpresaCobroMonedaPatchSerializer,
    payload_admin_desde_patch,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def auth_client():
    client = APIClient()
    user = SimpleNamespace(is_authenticated=True, empresa_id=42, id=1, pk=1)
    client.force_authenticate(user=user)
    return client


@patch("ewoa.core.views.empresa_cobro_moneda_views.get_empresa_cobro_moneda_config")
def test_get_cobro_moneda_ok(mock_get, auth_client):
    mock_get.return_value = {
        "moneda_pago": "USD",
        "tipo_factura": "colombiana",
        "datos_extranjeros": None,
        "cambio_programado": None,
    }
    response = auth_client.get("/api/empresa/cobro-moneda/")
    assert response.status_code == 200
    assert response.json()["moneda_pago"] == "USD"
    mock_get.assert_called_once_with(42)


@patch("ewoa.core.views.empresa_cobro_moneda_views.get_empresa_cobro_moneda_config")
def test_get_admin_sin_configurar_503(mock_get, auth_client):
    mock_get.side_effect = AdminApiConfigurationError()
    response = auth_client.get("/api/empresa/cobro-moneda/")
    assert response.status_code == 503
    assert "disponible" in response.json()["detail"].lower()


@patch("ewoa.core.views.empresa_cobro_moneda_views.get_empresa_cobro_moneda_config")
def test_get_http_error_502(mock_get, auth_client):
    mock_get.side_effect = requests.HTTPError(response=requests.Response())
    response = auth_client.get("/api/empresa/cobro-moneda/")
    assert response.status_code == 502


@patch("ewoa.core.views.empresa_cobro_moneda_views.patch_empresa_cobro_moneda_config")
def test_patch_cobro_moneda_ok(mock_patch, auth_client):
    mock_patch.return_value = {
        "moneda_pago": "COP",
        "tipo_factura": "colombiana",
        "datos_extranjeros": None,
        "cambio_programado": None,
    }
    body = {
        "moneda_pago": "COP",
        "tipo_factura": "colombiana",
        "confirmar_cambio": True,
    }
    response = auth_client.patch("/api/empresa/cobro-moneda/", body, format="json")
    assert response.status_code == 200
    mock_patch.assert_called_once_with(42, body)


@patch("ewoa.core.views.empresa_cobro_moneda_views.patch_empresa_cobro_moneda_config")
def test_patch_reenvia_400_admin(mock_patch, auth_client):
    resp = requests.Response()
    resp.status_code = 400
    resp._content = b'{"error":["Pa\\u00eds inv\\u00e1lido"]}'
    mock_patch.side_effect = requests.HTTPError(response=resp)
    response = auth_client.patch(
        "/api/empresa/cobro-moneda/",
        {"moneda_pago": "USD", "tipo_factura": "extranjera", "confirmar_cambio": True},
        format="json",
    )
    assert response.status_code == 400
    assert "error" in response.json()


@patch("ewoa.core.views.empresa_cobro_moneda_views.patch_empresa_cobro_moneda_config")
def test_patch_reenvia_409_admin(mock_patch, auth_client):
    resp = requests.Response()
    resp.status_code = 409
    resp._content = b'{"detail":"Cambio pendiente de confirmaci\\u00f3n"}'
    mock_patch.side_effect = requests.HTTPError(response=resp)
    response = auth_client.patch(
        "/api/empresa/cobro-moneda/",
        {"moneda_pago": "USD", "tipo_factura": "colombiana", "confirmar_cambio": False},
        format="json",
    )
    assert response.status_code == 409


@patch("ewoa.core.views.empresa_cobro_moneda_views.patch_empresa_cobro_moneda_config")
def test_patch_sin_config_admin_503(mock_patch, auth_client):
    mock_patch.side_effect = AdminApiConfigurationError()
    response = auth_client.patch(
        "/api/empresa/cobro-moneda/",
        {"moneda_pago": "COP", "tipo_factura": "colombiana", "confirmar_cambio": True},
        format="json",
    )
    assert response.status_code == 503


def test_patch_body_vacio_400(auth_client):
    response = auth_client.patch("/api/empresa/cobro-moneda/", {}, format="json")
    assert response.status_code == 400


@patch("ewoa.core.views.empresa_cobro_moneda_views.patch_empresa_cobro_moneda_config")
def test_patch_aplica_desde_iso_en_payload(mock_patch, auth_client):
    mock_patch.return_value = {"moneda_pago": "USD"}
    response = auth_client.patch(
        "/api/empresa/cobro-moneda/",
        {
            "moneda_pago": "USD",
            "tipo_factura": "colombiana",
            "aplica_desde": "2026-11-01",
        },
        format="json",
    )
    assert response.status_code == 200
    payload = mock_patch.call_args[0][1]
    assert payload["aplica_desde"] == "2026-11-01"
    assert isinstance(payload["aplica_desde"], str)


@patch("ewoa.core.views.empresa_cobro_moneda_views.patch_empresa_cobro_moneda_config")
def test_patch_no_envia_confirmar_cambio_si_omitido(mock_patch, auth_client):
    mock_patch.return_value = {"moneda_pago": "COP"}
    auth_client.patch(
        "/api/empresa/cobro-moneda/",
        {"moneda_pago": "COP", "tipo_factura": "colombiana"},
        format="json",
    )
    payload = mock_patch.call_args[0][1]
    assert "confirmar_cambio" not in payload


@patch("ewoa.core.views.empresa_cobro_moneda_views.patch_empresa_cobro_moneda_config")
def test_patch_invalid_json_admin_502(mock_patch, auth_client):
    from ewoa.core.errors.admin_api import AdminApiInvalidJsonError

    mock_patch.side_effect = AdminApiInvalidJsonError()
    response = auth_client.patch(
        "/api/empresa/cobro-moneda/",
        {"moneda_pago": "COP", "tipo_factura": "colombiana", "confirmar_cambio": True},
        format="json",
    )
    assert response.status_code == 502


def test_payload_helper_rechaza_claves_extra_en_validated():
    ser = EmpresaCobroMonedaPatchSerializer(
        data={
            "moneda_pago": "COP",
            "tipo_factura": "colombiana",
            "campo_interno": "hack",
        }
    )
    assert ser.is_valid()
    payload = payload_admin_desde_patch(ser)
    assert "campo_interno" not in payload


def test_get_sin_empresa():
    client = APIClient()
    user = SimpleNamespace(is_authenticated=True, empresa_id=None, id=1, pk=1)
    client.force_authenticate(user=user)
    response = client.get("/api/empresa/cobro-moneda/")
    assert response.status_code == 400
