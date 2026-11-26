"""API/service — conceptos de retención (catálogo Admin réplica, solo lectura)."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import Permission

from ewoa.contabilidad.errors.errores_concepto_retencion import (
    ConceptoRetencionNotFoundError,
    ConceptoRetencionPermissionError,
)
from ewoa.contabilidad.services.concepto_retencion_service import (
    ConceptoRetencionService,
)
from ewoa.contabilidad.tests.factories import ConceptoRetencionFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/concepto-retencion/"


def _user_with_perms(*codenames: str):
    user = UserFactory()
    for codename in codenames:
        perm = Permission.objects.get(codename=codename)
        user.user_permissions.add(perm)
    user.save()
    return user


def _error_code(response) -> str:
    data = response.data
    if isinstance(data, dict) and "code" in data:
        return data["code"]
    if isinstance(data, dict) and "errors" in data:
        return data["errors"][0]["code"]
    return str(data)


@pytest.mark.django_db
@pytest.mark.unit
class TestConceptoRetencionService:
    def test_listar_con_registros(self):
        user = _user_with_perms("view_conceptoretencion")
        ConceptoRetencionFactory(concepto="Honorarios", anio=2026)
        ConceptoRetencionFactory(concepto="Arrendamiento", anio=2025)
        out = ConceptoRetencionService.listar(user)
        assert out["message"] == "Conceptos de retención"
        assert len(out["data"]) >= 2
        assert "pct_declarante" in out["data"][0]
        assert "pct_no_declarante" in out["data"][0]
        assert "valor_base_uvt" in out["data"][0]

    def test_listar_filtra_por_anio(self):
        user = _user_with_perms("view_conceptoretencion")
        ConceptoRetencionFactory(concepto="A", anio=2026)
        ConceptoRetencionFactory(concepto="B", anio=2025)
        out = ConceptoRetencionService.listar(user, anio=2026)
        assert all(row["anio"] == 2026 for row in out["data"])
        assert any(row["concepto"] == "A" for row in out["data"])

    def test_listar_filtra_por_concepto(self):
        user = _user_with_perms("view_conceptoretencion")
        ConceptoRetencionFactory(concepto="Honorarios profesionales", anio=2026)
        ConceptoRetencionFactory(concepto="Compras", anio=2026)
        out = ConceptoRetencionService.listar(user, concepto="honor")
        assert len(out["data"]) >= 1
        assert all("honor" in row["concepto"].lower() for row in out["data"])

    def test_listar_sin_permiso_cret_001(self):
        user = UserFactory()
        with pytest.raises(ConceptoRetencionPermissionError) as exc:
            ConceptoRetencionService.listar(user)
        assert exc.value.detail["code"] == "CRET_001"

    def test_obtener_por_id_ok(self):
        user = _user_with_perms("view_conceptoretencion")
        concepto = ConceptoRetencionFactory()
        out = ConceptoRetencionService.obtener_por_id(user, concepto.id)
        assert out["data"]["id"] == concepto.id
        assert out["data"]["concepto"] == concepto.concepto

    def test_obtener_inexistente_cret_002(self):
        user = _user_with_perms("view_conceptoretencion")
        with pytest.raises(ConceptoRetencionNotFoundError) as exc:
            ConceptoRetencionService.obtener_por_id(user, 999999)
        assert exc.value.detail["code"] == "CRET_002"


@pytest.mark.django_db
class TestConceptoRetencionAPI:
    def test_list_ok(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        ConceptoRetencionFactory(concepto="API Hon", anio=2026)
        response = api_client.get(URL, {"anio": 2026})
        assert response.status_code == 200, response.data
        assert response.data["message"] == "Conceptos de retención"
        assert any(r["concepto"] == "API Hon" for r in response.data["data"])

    def test_list_anio_invalido(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        response = api_client.get(URL, {"anio": "abc"})
        assert response.status_code == 400
        assert response.data["code"] == "CRET_003"

    def test_retrieve_ok(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        concepto = ConceptoRetencionFactory()
        response = api_client.get(f"{URL}{concepto.id}/")
        assert response.status_code == 200
        assert response.data["data"]["id"] == concepto.id

    def test_retrieve_no_encontrado(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        response = api_client.get(f"{URL}999999/")
        assert response.status_code == 404
        assert _error_code(response) == "CRET_002"

    def test_list_sin_permiso(self, api_client):
        user = UserFactory(is_superuser=False)
        api_client.force_authenticate(user=user)
        response = api_client.get(URL)
        assert response.status_code in (403, 401)

    def test_post_no_permitido(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        response = api_client.post(URL, {"concepto": "X", "anio": 2026}, format="json")
        assert response.status_code in (405, 403)
