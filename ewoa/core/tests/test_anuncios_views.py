# pylint: disable=redefined-outer-name
"""Proxy de anuncios: la sesión manda, el body no elige usuario."""

import pytest
from rest_framework.test import APIClient

from ewoa.core.services.anuncios_admin_client import (
    AnunciosAdminNoDisponible,
)


@pytest.fixture
def auth_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.mark.django_db
def test_pendientes_sin_empresa_devuelve_lista_vacia(auth_client, monkeypatch):
    def _no_llamar(*_args, **_kwargs):
        raise AssertionError("no debe llamar al admin")

    monkeypatch.setattr(
        "ewoa.core.views.anuncios_views.listar_anuncios_pendientes",
        _no_llamar,
    )
    response = auth_client.get("/api/anuncios/pendientes/")
    assert response.status_code == 200
    assert response.data == []


@pytest.mark.django_db
def test_pendientes_usa_usuario_y_empresa_de_sesion(auth_client, user, monkeypatch):
    user.empresa_id = 44
    captura = {}

    def _fake(user_id, empresa_id):
        captura["ids"] = (user_id, empresa_id)
        return [{"id": 1, "titulo": "Novedad"}]

    monkeypatch.setattr(
        "ewoa.core.views.anuncios_views.listar_anuncios_pendientes",
        _fake,
    )
    response = auth_client.get("/api/anuncios/pendientes/")
    assert response.status_code == 200
    assert response.data[0]["titulo"] == "Novedad"
    assert captura["ids"] == (user.id, 44)


@pytest.mark.django_db
def test_visto_ignora_ids_del_body(auth_client, user, monkeypatch):
    user.empresa_id = 44
    captura = {}

    def _fake(anuncio_id, user_id, empresa_id):
        captura["args"] = (anuncio_id, user_id, empresa_id)
        return {"visto": True, "creado": True}

    monkeypatch.setattr(
        "ewoa.core.views.anuncios_views.marcar_anuncio_visto",
        _fake,
    )
    response = auth_client.post(
        "/api/anuncios/9/visto/",
        {"user_id": 1, "empresa_id": 2},
        format="json",
    )
    assert response.status_code == 200
    assert captura["args"] == (9, user.id, 44)


@pytest.mark.django_db
def test_pendientes_admin_caido_503(auth_client, user, monkeypatch):
    user.empresa_id = 44

    def _caer(*_args, **_kwargs):
        raise AnunciosAdminNoDisponible

    monkeypatch.setattr(
        "ewoa.core.views.anuncios_views.listar_anuncios_pendientes",
        _caer,
    )
    response = auth_client.get("/api/anuncios/pendientes/")
    assert response.status_code == 503


@pytest.mark.django_db
def test_pendientes_sin_sesion_no_autoriza():
    response = APIClient().get("/api/anuncios/pendientes/")
    assert response.status_code in (401, 403)
