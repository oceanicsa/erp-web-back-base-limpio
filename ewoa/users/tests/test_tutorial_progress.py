import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from ewoa.users.models import UsuarioTutorialProgreso
from ewoa.users.services import tutorial_progress_service as tutorial_service
from ewoa.users.services.tutorial_progress_service import MAX_ONBOARDING_AUTO_PROMPTS

pytestmark = pytest.mark.django_db


@pytest.fixture
def auth_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class TestTutorialProgresoAPI:
    def test_get_me_creates_default_progress(self, auth_client, user):
        url = reverse("api:tutorial_progreso-me")
        response = auth_client.get(url)

        assert response.status_code == status.HTTP_200_OK
        data = response.data["data"]
        assert data["onboarding_prompt_views"] == 0
        assert data["should_show_onboarding_prompt"] is True
        assert data["modules"]["onboarding"]["step_id"] == "welcome"
        assert UsuarioTutorialProgreso.objects.filter(usuario=user).exists()

    def test_patch_me_updates_module(self, auth_client, user):
        url = reverse("api:tutorial_progreso-me")
        response = auth_client.patch(
            url,
            {
                "module": "productos",
                "step_id": "fill-descripcion",
                "completed": False,
            },
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK
        module = response.data["data"]["modules"]["productos"]
        assert module["step_id"] == "fill-descripcion"
        assert module["completed"] is False

    def test_get_me_includes_pos_and_cxc_modules(self, auth_client):
        url = reverse("api:tutorial_progreso-me")
        response = auth_client.get(url)

        assert response.status_code == status.HTTP_200_OK
        modules = response.data["data"]["modules"]
        assert modules["pos"]["step_id"] == "welcome"
        assert modules["pos"]["completed"] is False
        assert modules["cxc"]["step_id"] == "welcome"
        assert modules["cxc"]["completed"] is False

    def test_patch_me_persists_pos_step_for_resume(self, auth_client, user):
        url = reverse("api:tutorial_progreso-me")
        auth_client.patch(
            url,
            {"module": "pos", "step_id": "abrir-dia-fecha", "completed": False},
            format="json",
        )

        progress = UsuarioTutorialProgreso.objects.get(usuario=user)
        assert progress.pos_step_id == "abrir-dia-fecha"
        assert progress.pos_completed is False

        response = auth_client.get(url)
        assert response.data["data"]["modules"]["pos"]["step_id"] == "abrir-dia-fecha"

    def test_registrar_vista_bienvenida_increments_counter(self, auth_client):
        url = reverse("api:tutorial_progreso-registrar-vista-bienvenida")

        for expected in (1, 2, 3):
            response = auth_client.post(url)
            assert response.status_code == status.HTTP_200_OK
            assert response.data["data"]["onboarding_prompt_views"] == expected

        response = auth_client.post(url)
        assert response.data["data"]["onboarding_prompt_views"] == 3
        assert response.data["data"]["should_show_onboarding_prompt"] is False

    def test_descartar_prompt_bienvenida_stops_auto_prompt(self, auth_client):
        url = reverse("api:tutorial_progreso-descartar-prompt-bienvenida")
        response = auth_client.post(url)

        assert response.status_code == status.HTTP_200_OK
        data = response.data["data"]
        assert data["onboarding_prompt_views"] == MAX_ONBOARDING_AUTO_PROMPTS
        assert data["should_show_onboarding_prompt"] is False

        response = auth_client.post(url)
        assert response.status_code == status.HTTP_200_OK
        assert (
            response.data["data"]["onboarding_prompt_views"]
            == MAX_ONBOARDING_AUTO_PROMPTS
        )

    def test_reset_modulo(self, auth_client):
        me_url = reverse("api:tutorial_progreso-me")
        auth_client.patch(
            me_url,
            {"module": "factura", "step_id": "form-tercero", "completed": False},
            format="json",
        )

        reset_url = reverse(
            "api:tutorial_progreso-reset-modulo", kwargs={"module_key": "factura"}
        )
        response = auth_client.delete(reset_url)

        assert response.status_code == status.HTTP_200_OK
        assert response.data["data"]["modules"]["factura"]["step_id"] == "welcome"

    def test_migrar_legacy_payload(self, auth_client):
        url = reverse("api:tutorial_progreso-migrar")
        response = auth_client.post(
            url,
            {
                "onboarding_prompt_views": 2,
                "modules": {
                    "onboarding": {"step_id": "dashboard-kpis", "completed": False},
                    "productos": {
                        "step_id": "submit-create",
                        "completed": False,
                        "product_id": 42,
                    },
                },
            },
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK
        data = response.data["data"]
        assert data["onboarding_prompt_views"] == 2
        assert data["modules"]["onboarding"]["step_id"] == "dashboard-kpis"
        assert data["modules"]["productos"]["step_id"] == "submit-create"
        assert data["modules"]["productos"]["product_id"] == 42

    def test_complete_onboarding_stops_auto_prompt(self, auth_client):
        me_url = reverse("api:tutorial_progreso-me")
        response = auth_client.patch(
            me_url,
            {"module": "onboarding", "step_id": "complete", "completed": True},
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK
        assert (
            response.data["data"]["onboarding_prompt_views"]
            == MAX_ONBOARDING_AUTO_PROMPTS
        )
        assert response.data["data"]["should_show_onboarding_prompt"] is False

    def test_empty_progress_payload_no_muestra_prompt(self):
        payload = tutorial_service.empty_progress_payload()
        assert payload["schema_pending"] is True
        assert payload["should_show_onboarding_prompt"] is False

    def test_get_me_schema_pending_no_muestra_prompt(self, auth_client, monkeypatch):
        def _raise(*_a, **_k):
            raise tutorial_service.TutorialSchemaNotReady()

        monkeypatch.setattr(tutorial_service, "get_or_create_progress", _raise)
        url = reverse("api:tutorial_progreso-me")
        response = auth_client.get(url)

        assert response.status_code == status.HTTP_200_OK
        assert response.data["schema_pending"] is True
        assert response.data["data"]["should_show_onboarding_prompt"] is False
        assert response.data["data"]["schema_pending"] is True

    def test_patch_me_schema_pending_retorna_503(self, auth_client, monkeypatch):
        def _raise(*_a, **_k):
            raise tutorial_service.TutorialSchemaNotReady()

        monkeypatch.setattr(tutorial_service, "update_module_progress", _raise)
        url = reverse("api:tutorial_progreso-me")
        response = auth_client.patch(
            url,
            {"module": "productos", "step_id": "fill-descripcion"},
            format="json",
        )

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert response.data["schema_pending"] is True
        assert response.data["data"]["should_show_onboarding_prompt"] is False
