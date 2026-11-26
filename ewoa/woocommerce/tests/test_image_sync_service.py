"""Sincronización de fotos de producto hacia WooCommerce (S3 o base64)."""

from unittest.mock import MagicMock, patch

import pytest

from ewoa.inventory.tests.factories import ProductoFactory
from ewoa.woocommerce.services.image_sync_service import ImageSyncService

S3_KEY = "data_clients/suscriptor_1/empresa_1/productos/producto_9/foto_abc.jpg"


@pytest.mark.django_db
class TestImageSyncServiceFoto:
    def _servicio(self):
        client = MagicMock()
        servicio = ImageSyncService(client=client)
        return servicio, client

    def test_s3_key_descarga_y_sube_data_uri(self):
        producto = ProductoFactory(codigo="SKU-S3", foto=S3_KEY)
        servicio, client = self._servicio()
        client.api.get.return_value.json.return_value = [{"id": 44}]
        client.api.put.return_value.status_code = 200

        with (
            patch(
                "ewoa.woocommerce.services.image_sync_service.ConnectionService.ensure_can_sync"
            ),
            patch(
                "ewoa.woocommerce.services.image_sync_service.download_producto_foto_bytes",
                return_value=(b"\xff\xd8\xff", "image/jpeg"),
            ),
        ):
            result = servicio.sincronizar(["SKU-S3"])

        assert "SKU-S3" in result["fotos_subidas"]
        payload = client.api.put.call_args[0][1]
        src = payload["images"][0]["src"]
        assert src.startswith("data:image/jpeg;base64,")
        assert payload["images"][0]["name"] == "SKU-S3.jpg"
        assert producto.codigo == "SKU-S3"

    def test_s3_key_sin_descarga_no_llama_woocommerce(self):
        ProductoFactory(codigo="SKU-S3-FAIL", foto=S3_KEY)
        servicio, client = self._servicio()

        with (
            patch(
                "ewoa.woocommerce.services.image_sync_service.ConnectionService.ensure_can_sync"
            ),
            patch(
                "ewoa.woocommerce.services.image_sync_service.download_producto_foto_bytes",
                return_value=None,
            ),
        ):
            result = servicio.sincronizar(["SKU-S3-FAIL"])

        assert "SKU-S3-FAIL" in result["productos_foto_no_disponible"]
        client.api.get.assert_not_called()
        client.api.put.assert_not_called()

    def test_base64_legacy_sigue_funcionando(self):
        ProductoFactory(codigo="SKU-B64", foto="aGVsbG8=")
        servicio, client = self._servicio()
        client.api.get.return_value.json.return_value = [{"id": 7}]
        client.api.put.return_value.status_code = 200

        with patch(
            "ewoa.woocommerce.services.image_sync_service.ConnectionService.ensure_can_sync"
        ):
            result = servicio.sincronizar(["SKU-B64"])

        assert "SKU-B64" in result["fotos_subidas"]
        src = client.api.put.call_args[0][1]["images"][0]["src"]
        assert src == "data:image/jpeg;base64,aGVsbG8="

    def test_sin_foto(self):
        ProductoFactory(codigo="SKU-VACIO", foto=None)
        servicio, client = self._servicio()

        with patch(
            "ewoa.woocommerce.services.image_sync_service.ConnectionService.ensure_can_sync"
        ):
            result = servicio.sincronizar(["SKU-VACIO"])

        assert "SKU-VACIO" in result["productos_sin_foto"]
        client.api.get.assert_not_called()
