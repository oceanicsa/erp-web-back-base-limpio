"""Filtro «Usar en facturación» en búsqueda de productos y validación en ítems FV."""

import pytest

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import ProductoFactory
from ewoa.inventory.utils.producto_usar_en_facturacion import (
    validar_producto_usar_en_facturacion_en_documento,
)
from ewoa.inventory.errors.errores_documento_item import DocumentoItemCreateError


@pytest.mark.django_db
class TestProductoSearchUsarEnFacturacion:
    URL = "/api/inventario/productos/search_display_name/"
    URL_KIT = "/api/inventario/productos/search-display-name-filter-kit/"

    def test_sin_clase_documento_incluye_no_facturacion(self, api_client, admin):
        visible = ProductoFactory(
            descripcion="InsumoSinClaseXYZ",
            usar_en_facturacion=False,
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(self.URL, {"search": "InsumoSinClaseXYZ"})

        assert response.status_code == 200
        ids = {item["value"] for item in response.data}
        assert visible.id in ids

    def test_clase_fv_excluye_no_facturacion(self, api_client, admin):
        ProductoFactory(
            descripcion="InsumoFvOcultoABC",
            usar_en_facturacion=False,
        )
        visible = ProductoFactory(
            descripcion="InsumoFvVisibleABC",
            usar_en_facturacion=True,
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            self.URL,
            {
                "search": "InsumoFv",
                "clase_documento": TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            },
        )

        assert response.status_code == 200
        ids = {item["value"] for item in response.data}
        assert visible.id in ids
        assert len(ids) == 1

    def test_clase_movimiento_incluye_no_facturacion(self, api_client, admin):
        oculto_en_fv = ProductoFactory(
            descripcion="InsumoMovimientoQWE",
            usar_en_facturacion=False,
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            self.URL,
            {
                "search": "InsumoMovimientoQWE",
                "clase_documento": TipoDocumentoConstants.CLASE_MOVIMIENTO,
            },
        )

        assert response.status_code == 200
        ids = {item["value"] for item in response.data}
        assert oculto_en_fv.id in ids

    def test_busqueda_kit_sin_clase_incluye_no_facturacion(self, api_client, admin):
        componente = ProductoFactory(
            descripcion="CompKitNoFactRST",
            es_kit=False,
            usar_en_facturacion=False,
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            self.URL_KIT,
            {"search": "CompKitNoFactRST", "es_kit": "false"},
        )

        assert response.status_code == 200
        ids = {item["value"] for item in response.data}
        assert componente.id in ids


@pytest.mark.django_db
def test_validacion_producto_no_facturacion_solo_fv():
    producto = ProductoFactory(usar_en_facturacion=False)

    with pytest.raises(DocumentoItemCreateError):
        validar_producto_usar_en_facturacion_en_documento(
            producto,
            TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        )

    validar_producto_usar_en_facturacion_en_documento(
        producto,
        TipoDocumentoConstants.CLASE_MOVIMIENTO,
    )
