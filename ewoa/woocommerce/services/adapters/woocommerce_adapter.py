"""Adaptador WooCommerce: prueba de conexión y cliente API."""

from __future__ import annotations

from typing import Any, Dict, Optional

from ewoa.woocommerce.constants import DEFAULT_WC_VERSION
from ewoa.woocommerce.wc_library import get_wc_api_class

API = get_wc_api_class()


class WooCommercePlatformAdapter:
    platform = "woocommerce"

    @classmethod
    def validate_credentials_payload(cls, credentials: Dict[str, Any]) -> None:
        missing = [
            k
            for k in ("consumer_key", "consumer_secret")
            if not (credentials.get(k) or "").strip()
        ]
        if missing:
            raise ValueError(f"Faltan credenciales: {', '.join(missing)}")

    @classmethod
    def test_connection(
        cls,
        store_url: str,
        credentials: Dict[str, Any],
        *,
        api_version: str = DEFAULT_WC_VERSION,
        query_string_auth: bool = False,
        timeout: int = 30,
    ) -> Dict[str, Any]:
        store_url = (store_url or "").strip().rstrip("/")
        if not store_url:
            raise ValueError("La URL de la tienda es obligatoria.")
        cls.validate_credentials_payload(credentials)

        api = API(
            url=store_url,
            consumer_key=credentials["consumer_key"].strip(),
            consumer_secret=credentials["consumer_secret"].strip(),
            wp_api=True,
            version=api_version or DEFAULT_WC_VERSION,
            timeout=timeout,
            query_string_auth=query_string_auth,
        )
        response = api.get("data")
        if response.status_code == 200:
            return {"ok": True, "message": "Conexión exitosa con WooCommerce."}
        message = "No se pudo validar la conexión."
        try:
            body = response.json()
            message = body.get("message", message)
        except Exception:
            message = response.reason or message
        return {
            "ok": False,
            "message": message,
            "status_code": response.status_code,
        }

    @classmethod
    def build_client_config(
        cls,
        store_url: str,
        credentials: Dict[str, Any],
        *,
        api_version: str = DEFAULT_WC_VERSION,
        query_string_auth: bool = False,
        timeout: int = 240,
    ) -> Dict[str, Any]:
        cls.validate_credentials_payload(credentials)
        return {
            "url": store_url.rstrip("/"),
            "consumer_key": credentials["consumer_key"].strip(),
            "consumer_secret": credentials["consumer_secret"].strip(),
            "version": api_version or DEFAULT_WC_VERSION,
            "query_string_auth": query_string_auth,
            "timeout": timeout,
        }

    @classmethod
    def create_api(
        cls,
        config: Dict[str, Any],
    ) -> API:
        return API(
            url=config["url"],
            consumer_key=config["consumer_key"],
            consumer_secret=config["consumer_secret"],
            wp_api=True,
            version=config.get("version", DEFAULT_WC_VERSION),
            timeout=config.get("timeout", 240),
            query_string_auth=config.get("query_string_auth", False),
        )
