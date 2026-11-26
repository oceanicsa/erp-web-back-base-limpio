"""
Búsqueda autocomplete de domiciliarios (search_display_name).
"""

import pytest

from ewoa.common.tests.factories import DomiciliarioFactory


@pytest.mark.django_db
class TestDomiciliarioSearchDisplayName:
    URL = "/api/general/domiciliarios/search_display_name/"

    def test_search_display_name_por_nombre(self, api_client, admin):
        dom = DomiciliarioFactory(nombre="Carlos Repartidor", activo=True)
        DomiciliarioFactory(nombre="Otro Nombre", activo=True)
        api_client.force_authenticate(user=admin)

        response = api_client.get(self.URL, {"search": "Carlos"})

        assert response.status_code == 200
        ids = {item["value"] for item in response.data}
        assert dom.id in ids
        assert len(ids) == 1
