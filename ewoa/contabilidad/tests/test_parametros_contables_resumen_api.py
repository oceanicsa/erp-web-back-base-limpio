"""
API — resumen de parametrización contable.
"""

# pylint: disable=duplicate-code

from __future__ import annotations

import pytest

from ewoa.contabilidad.services.parametros_contables_resumen_service import AREA_KEYS

URL = "/api/contabilidad/parametros-resumen/"


@pytest.mark.django_db
class TestParametrosContablesResumenApi:
    def test_resumen_devuelve_once_areas(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        response = api_client.get(URL)
        assert response.status_code == 200, response.data
        data = response.data["data"]
        assert len(data["areas"]) == 11
        assert [area["key"] for area in data["areas"]] == list(AREA_KEYS)
        nomina = next(a for a in data["areas"] if a["key"] == "nomina-reglas")
        assert "total" in nomina
        assert "configuradas" in nomina
        assert "pendientes" in nomina
        assert "totalReglas" in data
        assert "reglasConfiguradas" in data
        assert "porcentaje" in data

    def test_resumen_requiere_autenticacion(self, api_client):
        response = api_client.get(URL)
        assert response.status_code in (401, 403)
