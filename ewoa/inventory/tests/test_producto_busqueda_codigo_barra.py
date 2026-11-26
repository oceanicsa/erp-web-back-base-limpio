"""Búsqueda de productos por código de barras."""

import pytest

from ewoa.inventory.tests.factories import (
    ProductoCodigoBarraFactory,
    ProductoFactory,
)


@pytest.mark.django_db
class TestProductoBusquedaCodigoBarra:
    URL_SEARCH = "/api/inventario/productos/search_display_name/"
    URL_LIST = "/api/inventario/productos/"

    def test_search_display_name_encuentra_por_codigo_barra(
        self, api_client, admin
    ):
        producto = ProductoFactory(
            descripcion="RepuestoBusquedaBarraZZ",
            codigo="RBZZ01",
        )
        ProductoCodigoBarraFactory(
            producto=producto,
            codigo_barra="7701234567890",
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            self.URL_SEARCH,
            {"search": "7701234567890"},
        )

        assert response.status_code == 200
        ids = {item["value"] for item in response.data}
        assert producto.id in ids

    def test_list_search_encuentra_por_codigo_barra(self, api_client, admin):
        producto = ProductoFactory(
            descripcion="OtroRepuestoBarraYY",
            codigo="ORYY02",
        )
        ProductoCodigoBarraFactory(
            producto=producto,
            codigo_barra="0002",
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            self.URL_LIST,
            {"search": "0002", "page_size": 50},
        )

        assert response.status_code == 200
        results = response.data.get("results", response.data)
        ids = {row["id"] for row in results}
        assert producto.id in ids
