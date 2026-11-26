"""Cliente REST WooCommerce (wrapper sobre librería oficial)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from ewoa.woocommerce.errors import WooCommerceConnectionError
from ewoa.woocommerce.services.adapters.woocommerce_adapter import (
    WooCommercePlatformAdapter,
)
from ewoa.woocommerce.services.wc_config_service import WooCommerceConfigService


class WooCommerceClient:
    """Instancia por sincronización; valida conexión al crear."""

    def __init__(
        self, config: Optional[Dict[str, Any]] = None, *, validate: bool = True
    ) -> None:
        cfg = config or WooCommerceConfigService.require_connection_settings()
        self._api = WooCommercePlatformAdapter.create_api(cfg)
        if validate:
            self._validate_connection()

    @property
    def api(self):
        return self._api

    @property
    def url(self) -> str:
        return self._api.url

    def _validate_connection(self) -> None:
        response = self._api.get("data")
        if response.status_code != 200:
            message = "Error de conexión"
            try:
                body = response.json()
                message = body.get("message", message)
            except Exception:
                pass
            raise WooCommerceConnectionError(
                detail={
                    "message": message,
                    "status_code": response.status_code,
                }
            )

    def get_all_products_skus(self, per_page: int = 50) -> tuple[list[str], list[dict]]:
        page = 1
        skus: list[str] = []
        data: list[dict] = []
        while True:
            response = self._api.get(
                "products", params={"per_page": per_page, "page": page}
            )
            if response.status_code != 200:
                break
            batch = response.json()
            if not batch:
                break
            for item in batch:
                skus.append(item.get("sku") or "")
                data.append(item)
            page += 1
        return skus, data

    def batch_products(
        self, create: Optional[List[dict]] = None, update: Optional[List[dict]] = None
    ) -> dict:
        payload: Dict[str, Any] = {}
        if create:
            payload["create"] = create
        if update:
            payload["update"] = update
        response = self._api.post("products/batch", payload)
        if response.status_code != 200:
            raise WooCommerceConnectionError(
                detail={
                    "message": response.reason or "batch products failed",
                    "status_code": response.status_code,
                }
            )
        return response.json()

    def batch_categories_create(self, items: List[dict]) -> dict:
        response = self._api.post("products/categories/batch", {"create": items})
        if response.status_code != 200:
            raise WooCommerceConnectionError(
                detail={
                    "message": response.reason or "batch categories failed",
                    "status_code": response.status_code,
                }
            )
        return response.json()

    def list_categories(self) -> List[dict]:
        response = self._api.get("products/categories", params={"per_page": 100})
        if response.status_code != 200:
            return []
        return response.json()

    def list_webhooks(self) -> List[dict]:
        response = self._api.get("webhooks")
        if response.status_code != 200:
            return []
        return response.json()

    def create_webhook(self, data: dict) -> dict:
        response = self._api.post("webhooks", data)
        return {"status_code": response.status_code, "body": self._safe_json(response)}

    def update_webhook(self, webhook_id: int, data: dict) -> dict:
        response = self._api.put(f"webhooks/{webhook_id}", data)
        return {"status_code": response.status_code, "body": self._safe_json(response)}

    @staticmethod
    def _safe_json(response) -> Any:
        try:
            return response.json()
        except Exception:
            return {}
