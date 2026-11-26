"""Grupo «Usar en facturación» en catálogo FV y validación de ítems."""

import pytest

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento_item import DocumentoItemCreateError
from ewoa.inventory.tests.factories import GrupoFactory, ProductoFactory
from ewoa.inventory.utils.producto_usar_en_facturacion import (
    validar_producto_usar_en_facturacion_en_documento,
)


@pytest.mark.django_db
class TestProductoSearchGrupoUsarEnFacturacion:
    URL = "/api/inventario/productos/search_display_name/"

    def test_clase_fv_excluye_producto_grupo_sin_facturacion(
        self, api_client, admin
    ):
        grupo = GrupoFactory(usar_en_facturacion=False)
        oculto = ProductoFactory(
            descripcion="ProdGrupoOcultoZYX",
            grupo=grupo,
            usar_en_facturacion=True,
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            self.URL,
            {
                "search": "ProdGrupoOcultoZYX",
                "clase_documento": TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            },
        )

        assert response.status_code == 200
        ids = {item["value"] for item in response.data}
        assert oculto.id not in ids

    def test_clase_movimiento_incluye_producto_grupo_sin_facturacion(
        self, api_client, admin
    ):
        grupo = GrupoFactory(usar_en_facturacion=False)
        producto = ProductoFactory(
            descripcion="ProdGrupoMovQWE",
            grupo=grupo,
            usar_en_facturacion=True,
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            self.URL,
            {
                "search": "ProdGrupoMovQWE",
                "clase_documento": TipoDocumentoConstants.CLASE_MOVIMIENTO,
            },
        )

        assert response.status_code == 200
        ids = {item["value"] for item in response.data}
        assert producto.id in ids


@pytest.mark.django_db
class TestGrupoListUsarEnFacturacion:
    URL = "/api/inventario/producto-grupo/"

    def test_clase_fv_excluye_grupo_apagado(self, api_client, admin):
        visible = GrupoFactory(
            descripcion="GrupoFvVisibleABC",
            usar_en_facturacion=True,
        )
        GrupoFactory(
            descripcion="GrupoFvOcultoABC",
            usar_en_facturacion=False,
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            self.URL,
            {
                "search": "GrupoFv",
                "clase_documento": TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            },
        )

        assert response.status_code == 200
        ids = {item["id"] for item in response.data["results"]}
        assert visible.id in ids
        assert len(ids) == 1


@pytest.mark.django_db
def test_validacion_grupo_no_facturacion_solo_fv():
    grupo = GrupoFactory(usar_en_facturacion=False)
    producto = ProductoFactory(grupo=grupo, usar_en_facturacion=True)

    with pytest.raises(DocumentoItemCreateError):
        validar_producto_usar_en_facturacion_en_documento(
            producto,
            TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        )

    validar_producto_usar_en_facturacion_en_documento(
        producto,
        TipoDocumentoConstants.CLASE_MOVIMIENTO,
    )
