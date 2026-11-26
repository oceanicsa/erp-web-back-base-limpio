"""Sincronización de imágenes de producto (``Producto.foto``) hacia WooCommerce."""

from __future__ import annotations

import base64
import logging
from typing import Any, Dict, List, Optional, Tuple

from ewoa.inventory.models.productos import Producto
from ewoa.inventory.utils.s3_productos import (
    _guess_extension_and_content_type,
    download_producto_foto_bytes,
    is_base64_image,
    is_s3_key,
)
from ewoa.woocommerce.models.sync_log import WooCommerceSyncOperacion
from ewoa.woocommerce.services.connection_service import ConnectionService
from ewoa.woocommerce.services.sync_log_service import SyncLogService
from ewoa.woocommerce.services.wc_client import WooCommerceClient

logger = logging.getLogger(__name__)


class ImageSyncService:
    def __init__(self, client: Optional[WooCommerceClient] = None) -> None:
        self.client = client or WooCommerceClient()
        self.respuesta: Dict[str, Any] = {
            "fotos_subidas": [],
            "productos_actualizados": [],
            "productos_sin_foto": [],
            "productos_no_actualizados": [],
            "productos_con_error": [],
            "productos_foto_no_disponible": [],
        }

    def sincronizar(
        self,
        codigos: List[str],
        *,
        usuario_username: Optional[str] = None,
    ) -> Dict[str, Any]:
        ConnectionService.ensure_can_sync(productos=True)
        with SyncLogService.track(
            WooCommerceSyncOperacion.IMAGENES,
            parametros={"codigos": codigos},
            usuario_username=usuario_username,
        ) as log:
            for codigo in codigos:
                self._sync_one(codigo.strip())
            log.respuesta = self.respuesta
            return self.respuesta

    def _sync_one(self, codigo: str) -> None:
        if not codigo:
            return
        try:
            producto = Producto.objects.get(codigo=codigo)
        except Producto.DoesNotExist:
            self.respuesta["productos_con_error"].append(codigo)
            return

        if not producto.foto:
            self.respuesta["productos_sin_foto"].append(codigo)
            return

        imagen = self._payload_imagen(producto, codigo)
        if not imagen:
            self.respuesta["productos_foto_no_disponible"].append(codigo)
            return

        wc_products = self.client.api.get("products", params={"sku": codigo}).json()
        if not wc_products:
            self.respuesta["productos_no_actualizados"].append(codigo)
            return

        wc_id = wc_products[0]["id"]
        data_imagen = {"images": [imagen]}
        response = self.client.api.put(f"products/{wc_id}", data_imagen)
        if response.status_code == 200:
            self.respuesta["fotos_subidas"].append(codigo)
            self.respuesta["productos_actualizados"].append(codigo)
        else:
            self.respuesta["productos_con_error"].append(codigo)

    @staticmethod
    def _payload_imagen(producto: Producto, codigo: str) -> Optional[Dict[str, str]]:
        data_uri_ext = ImageSyncService._foto_a_data_uri(producto.foto)
        if not data_uri_ext:
            return None
        data_uri, extension = data_uri_ext
        alt = (producto.descripcion or codigo)[:200]
        return {
            "src": data_uri,
            "name": f"{codigo}.{extension}",
            "alt": alt,
        }

    @staticmethod
    def _foto_a_data_uri(foto: Any) -> Optional[Tuple[str, str]]:
        """Convierte ``Producto.foto`` (key S3, data URL o base64) a data URI + extensión."""
        if foto is None:
            return None
        if isinstance(foto, (bytes, memoryview)):
            raw = bytes(foto)
            if not raw:
                return None
            payload = base64.b64encode(raw).decode("ascii")
            return f"data:image/jpeg;base64,{payload}", "jpg"

        foto_str = str(foto).strip()
        if not foto_str:
            return None

        if is_s3_key(foto_str):
            descargada = download_producto_foto_bytes(foto_str)
            if not descargada:
                logger.warning("No se pudo descargar la foto S3 %s", foto_str)
                return None
            raw, content_type = descargada
            extension, content_type = ImageSyncService._extension_y_mime(
                content_type, foto_str
            )
            payload = base64.b64encode(raw).decode("ascii")
            return f"data:{content_type};base64,{payload}", extension

        if foto_str.startswith("data:image/"):
            extension, content_type, payload = _guess_extension_and_content_type(
                foto_str
            )
            return f"data:{content_type};base64,{payload}", extension

        if is_base64_image(foto_str):
            return f"data:image/jpeg;base64,{foto_str}", "jpg"

        return None

    @staticmethod
    def _extension_y_mime(content_type: str, s3_key: str) -> Tuple[str, str]:
        mime = (content_type or "").split(";")[0].strip().lower()
        mapping = {
            "image/jpeg": "jpg",
            "image/jpg": "jpg",
            "image/png": "png",
            "image/webp": "webp",
            "image/gif": "gif",
        }
        if mime in mapping:
            return mapping[mime], (
                "image/jpeg" if mime in ("image/jpeg", "image/jpg") else mime
            )
        lower = s3_key.lower()
        if lower.endswith(".jpg") or lower.endswith(".jpeg"):
            return "jpg", "image/jpeg"
        if lower.endswith(".webp"):
            return "webp", "image/webp"
        if lower.endswith(".gif"):
            return "gif", "image/gif"
        return "png", "image/png"
