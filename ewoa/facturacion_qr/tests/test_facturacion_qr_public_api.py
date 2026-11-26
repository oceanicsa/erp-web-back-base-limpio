"""
API pública /api/public/facturacion-qr/.
"""

# pylint: disable=redefined-outer-name

import pytest
from django.urls import reverse

from ewoa.common.tests.factories import (
    CiudadFactory,
    TerceroFactory,
    TipoDeIdentificacionFactory,
)
from ewoa.facturacion_qr.services.facturacion_qr_link_signing import sign_tienda_link
from ewoa.facturacion_qr.tests.conftest import _patch_linea_pedido

pytestmark = pytest.mark.django_db


def test_bootstrap_devuelve_token(api_client, fqr_tienda):
    sig = sign_tienda_link(empresa_id=fqr_tienda.empresa.id)
    url = reverse("api:facturacion_qr_public:bootstrap")
    response = api_client.post(url, {"sig": sig}, format="json")
    assert response.status_code == 200
    assert response.data["data"]["token"]
    assert response.data["data"]["modo"] == "tienda"


def test_session_publica(api_client, fqr_tienda):
    url = reverse(
        "api:facturacion_qr_public:session",
        kwargs={"token": fqr_tienda.token},
    )
    response = api_client.get(url)
    assert response.status_code == 200
    assert response.data["data"]["token"] == fqr_tienda.token


def test_order_publico_crea_documento(
    api_client, fqr_tienda, fqr_documento_abierto, monkeypatch
):
    _patch_linea_pedido(monkeypatch, fqr_documento_abierto)
    url = reverse("api:facturacion_qr_public:order")
    response = api_client.post(
        url,
        {
            "token": fqr_tienda.token,
            "items": [
                {
                    "producto_id": fqr_tienda.producto_id,
                    "cantidad": "1",
                }
            ],
        },
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["documento_id"]


def test_checkout_datos_publico(api_client, fqr_tienda, fqr_pedido):
    tipo_id = TipoDeIdentificacionFactory()
    TerceroFactory(identificacion="901555666", tipo_identificacion=tipo_id)
    url = reverse("api:facturacion_qr_public:checkout-datos")
    response = api_client.post(
        url,
        {
            "token": fqr_tienda.token,
            "documento_id": fqr_pedido["data"]["documento_id"],
            "numero_documento": "901555666",
            "tipo_identificacion_id": tipo_id.id,
            "nombre": "Comprador",
            "apellido": "Web",
        },
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["tercero_id"]


def test_checkout_opciones_publico(api_client, fqr_tienda):
    tipo = TipoDeIdentificacionFactory()
    ciudad = CiudadFactory(descripcion="Medellín")
    url = reverse("api:facturacion_qr_public:checkout-opciones")
    response = api_client.post(
        url,
        {"token": fqr_tienda.token, "buscar_ciudad": "medel"},
        format="json",
    )
    assert response.status_code == 200
    tipos_ids = [t["id"] for t in response.data["data"]["tipos_identificacion"]]
    ciudades_ids = [c["id"] for c in response.data["data"]["ciudades"]]
    assert tipo.id in tipos_ids
    assert ciudad.id in ciudades_ids


def test_checkout_opciones_ciudad_sin_tilde(api_client, fqr_tienda):
    ciudad = CiudadFactory(descripcion="Medellín")
    url = reverse("api:facturacion_qr_public:checkout-opciones")
    response = api_client.post(
        url,
        {"token": fqr_tienda.token, "buscar_ciudad": "medellin"},
        format="json",
    )
    assert response.status_code == 200
    ciudades_ids = [c["id"] for c in response.data["data"]["ciudades"]]
    assert ciudad.id in ciudades_ids


def test_checkout_opciones_sin_busqueda_no_lista_ciudades(api_client, fqr_tienda):
    url = reverse("api:facturacion_qr_public:checkout-opciones")
    response = api_client.post(url, {"token": fqr_tienda.token}, format="json")
    assert response.status_code == 200
    assert response.data["data"]["ciudades"] == []


def test_checkout_opciones_token_invalido(api_client):
    url = reverse("api:facturacion_qr_public:checkout-opciones")
    response = api_client.post(url, {"token": "no-existe"}, format="json")
    assert response.status_code >= 400
