"""
Pruebas API interna — mantenimiento ERP (sesiones y bloqueo).
"""

# pylint: disable=redefined-outer-name

import pytest
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

TOKEN = "test-token-erp-mantenimiento"


@pytest.fixture
def api_client():
    return APIClient()


@pytest.mark.django_db
class TestInternalErpMantenimientoAPI:
    @override_settings(ADMIN_SERVICE_TOKEN=TOKEN)
    def test_estado_acceso_sin_token(self, api_client):
        r = api_client.get("/api/internal/acceso-erp/estado/")
        assert r.status_code == 403

    @override_settings(ADMIN_SERVICE_TOKEN=TOKEN)
    def test_estado_acceso_ok(self, api_client):
        r = api_client.get(
            "/api/internal/acceso-erp/estado/",
            HTTP_X_ERP_SERVICE_TOKEN=TOKEN,
        )
        assert r.status_code == 200
        body = r.json()
        assert body["ok"] is True
        assert body["ingreso_bloqueado"] is False

    @override_settings(ADMIN_SERVICE_TOKEN=TOKEN)
    def test_bloquear_y_desbloquear_acceso(self, api_client):
        r = api_client.post(
            "/api/internal/acceso-erp/bloquear/",
            {"mensaje": "Actualizando", "mensaje_en": "Updating"},
            format="json",
            HTTP_X_ERP_SERVICE_TOKEN=TOKEN,
        )
        assert r.status_code == 200
        assert r.json()["ingreso_bloqueado"] is True

        r2 = api_client.post(
            "/api/internal/acceso-erp/desbloquear/",
            HTTP_X_ERP_SERVICE_TOKEN=TOKEN,
        )
        assert r2.status_code == 200
        assert r2.json()["ingreso_bloqueado"] is False

    @override_settings(ADMIN_SERVICE_TOKEN=TOKEN)
    def test_invalidate_all_sin_token(self, api_client):
        r = api_client.post("/api/internal/sessions/invalidate-all/")
        assert r.status_code == 403

    @override_settings(ADMIN_SERVICE_TOKEN=TOKEN)
    def test_invalidate_all_ok(self, api_client):
        store = SessionStore()
        store["_auth_user_id"] = "999"
        store.create()
        assert Session.objects.filter(expire_date__gte=timezone.now()).exists()

        r = api_client.post(
            "/api/internal/sessions/invalidate-all/",
            HTTP_X_ERP_SERVICE_TOKEN=TOKEN,
        )
        assert r.status_code == 200
        body = r.json()
        assert body["ok"] is True
        assert body["sessions_invalidated"] >= 1


@pytest.mark.django_db
@override_settings(ADMIN_SERVICE_TOKEN=TOKEN)
def test_middleware_503_cuando_bloqueado(api_client):
    from ewoa.core.services.erp_plataforma_acceso_service import bloquear_ingreso_erp

    bloquear_ingreso_erp(mensaje="En mantenimiento", mensaje_en="Maintenance")
    try:
        r = api_client.get(
            "/api/version/get_version/",
            HTTP_ACCEPT_LANGUAGE="en",
        )
        assert r.status_code == 200
        r2 = api_client.post(
            "/api/auth/login/",
            {"username": "x", "password": "y"},
            format="json",
            HTTP_ACCEPT_LANGUAGE="en",
        )
        assert r2.status_code == 503
        assert r2.json()["code"] == "ERP_ACTUALIZACION_EN_CURSO"
        assert "Maintenance" in r2.json()["detail"]
    finally:
        from ewoa.core.services.erp_plataforma_acceso_service import (
            desbloquear_ingreso_erp,
        )

        desbloquear_ingreso_erp()
