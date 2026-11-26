"""Pruebas de autocomplete de formas de pago: solo activas por defecto."""

import pytest

from ewoa.inventory.tests.factories import FormaDePagoFactory


@pytest.mark.django_db
class TestFormaDePagoSearchDisplayName:
    URL = "/api/general/formas-pago/search_display_name/"

    def test_search_display_name_excluye_inactivos(self, api_client, admin):
        activa = FormaDePagoFactory(
            descripcion="Forma Activa Busqueda",
            activo=True,
        )
        FormaDePagoFactory(
            descripcion="Forma Inactiva Busqueda",
            activo=False,
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(self.URL, {"search": "Busqueda"})

        assert response.status_code == 200
        ids = {item["value"] for item in response.data}
        assert activa.id in ids
        assert len(ids) == 1

    def test_search_display_name_permite_inactivos_con_flag(self, api_client, admin):
        inactiva = FormaDePagoFactory(
            descripcion="Forma Inactiva Flag",
            activo=False,
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            self.URL,
            {"search": "Inactiva Flag", "include_inactivos": "true"},
        )

        assert response.status_code == 200
        ids = {item["value"] for item in response.data}
        assert inactiva.id in ids
