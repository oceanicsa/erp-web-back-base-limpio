"""Adaptador Shopify (stub — fase posterior)."""

from __future__ import annotations

from typing import Any, Dict


class ShopifyPlatformAdapter:
    platform = "shopify"

    @classmethod
    def validate_credentials_payload(cls, credentials: Dict[str, Any]) -> None:
        missing = [
            k
            for k in ("api_key", "api_secret", "access_token")
            if not (credentials.get(k) or "").strip()
        ]
        if missing:
            raise ValueError(f"Faltan credenciales Shopify: {', '.join(missing)}")

    @classmethod
    def test_connection(
        cls,
        store_url: str,
        credentials: Dict[str, Any],
        **kwargs: Any,
    ) -> Dict[str, Any]:
        return {
            "ok": False,
            "message": "La integración con Shopify estará disponible en una próxima versión.",
        }
