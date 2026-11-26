"""Configuración WooCommerce: prioriza ``EcommerceConnection``, fallback ``configuracion``."""

from __future__ import annotations

import logging
import os
import secrets
from typing import List, Optional
from urllib.parse import urlparse, urlunparse

from django.conf import settings

logger = logging.getLogger("ewoa.woocommerce.order_webhook")

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.woocommerce.constants import (
    DEFAULT_BATCH_LIMIT,
    DEFAULT_PRECIO_NUMERO,
    DEFAULT_WC_VERSION,
    WC_AUTH_QUERY_STRING,
    WC_BODEGAS_STOCK_IDS,
    WC_CONSUMER_KEY,
    WC_CONSUMER_SECRET,
    WC_HOST,
    WC_LIMITE_BATCH,
    WC_PRECIO_NUMERO,
    WC_REGISTRAR_CATEGORIAS_GRUPOS,
    WC_SIGNATURE_SECRET,
    WC_VERSION,
)
from ewoa.woocommerce.errors import WooCommerceConfigError
from ewoa.woocommerce.models.connection import (
    EcommerceConnection,
    EcommerceConnectionStatus,
)
from ewoa.woocommerce.services.adapters.woocommerce_adapter import (
    WooCommercePlatformAdapter,
)
from ewoa.woocommerce.utils.store_url import (
    normalize_store_url,
    resolve_query_string_auth,
)


class WooCommerceConfigService:
    """Acceso tipado a parámetros WooCommerce del tenant."""

    @classmethod
    def _active_connection(cls) -> Optional[EcommerceConnection]:
        conn = EcommerceConnection.get_singleton()
        if (
            conn
            and conn.status == EcommerceConnectionStatus.ACTIVE
            and conn.store_url
            and conn.credentials_encrypted
        ):
            return conn
        return None

    @classmethod
    def require_connection_settings(cls) -> dict:
        conn = cls._active_connection()
        if conn and conn.platform == "woocommerce":
            creds = conn.get_credentials()
            store_url = normalize_store_url(conn.store_url or "")
            qsa = resolve_query_string_auth(store_url)
            legacy_qsa = ConfiguracionGeneral.get_bool(
                WC_AUTH_QUERY_STRING, default=False
            )
            if legacy_qsa:
                qsa = True
            return WooCommercePlatformAdapter.build_client_config(
                store_url,
                creds,
                api_version=ConfiguracionGeneral.get_text(
                    WC_VERSION, default=DEFAULT_WC_VERSION
                ),
                query_string_auth=qsa,
            )

        host = ConfiguracionGeneral.get_text(WC_HOST)
        key = ConfiguracionGeneral.get_text(WC_CONSUMER_KEY)
        secret = ConfiguracionGeneral.get_text(WC_CONSUMER_SECRET)
        missing = [
            name
            for name, val in (
                (WC_HOST, host),
                (WC_CONSUMER_KEY, key),
                (WC_CONSUMER_SECRET, secret),
            )
            if not val
        ]
        if missing:
            raise WooCommerceConfigError(
                detail={
                    "message": "Faltan parámetros de conexión WooCommerce",
                    "errors": [
                        {
                            "code": "WC_CFG_001",
                            "message": f"Configure la conexión e-commerce o '{k}'.",
                            "field": k,
                        }
                        for k in missing
                    ],
                }
            )
        return {
            "url": host.rstrip("/"),
            "consumer_key": key,
            "consumer_secret": secret,
            "version": ConfiguracionGeneral.get_text(
                WC_VERSION, default=DEFAULT_WC_VERSION
            ),
            "query_string_auth": ConfiguracionGeneral.get_bool(
                WC_AUTH_QUERY_STRING, default=False
            ),
            "timeout": 240,
        }

    @classmethod
    def batch_limit(cls) -> int:
        conn = cls._active_connection()
        if conn:
            return conn.batch_limit or DEFAULT_BATCH_LIMIT
        return (
            ConfiguracionGeneral.get_int(WC_LIMITE_BATCH, default=DEFAULT_BATCH_LIMIT)
            or DEFAULT_BATCH_LIMIT
        )

    @classmethod
    def precio_numero(cls) -> int:
        conn = cls._active_connection()
        if conn:
            return conn.precio_numero or DEFAULT_PRECIO_NUMERO
        return (
            ConfiguracionGeneral.get_int(
                WC_PRECIO_NUMERO, default=DEFAULT_PRECIO_NUMERO
            )
            or DEFAULT_PRECIO_NUMERO
        )

    @classmethod
    def registrar_categorias_grupos(cls) -> bool:
        conn = cls._active_connection()
        if conn:
            return conn.registrar_categorias_grupos
        return ConfiguracionGeneral.get_bool(
            WC_REGISTRAR_CATEGORIAS_GRUPOS, default=False
        )

    @classmethod
    def bodega_ids_para_stock(cls) -> List[int]:
        conn = cls._active_connection()
        raw = (
            conn.bodegas_stock_ids
            if conn
            else ConfiguracionGeneral.get_text(WC_BODEGAS_STOCK_IDS, default="")
        )
        if not raw.strip():
            return []
        ids: List[int] = []
        for part in raw.split(","):
            part = part.strip()
            if not part:
                continue
            try:
                ids.append(int(part))
            except ValueError:
                continue
        return ids

    @classmethod
    def signature_secret(cls) -> str:
        conn = cls._active_connection()
        if conn:
            secret = conn.get_webhook_secret()
            if secret:
                return secret
            secret = secrets.token_urlsafe(32)
            conn.set_webhook_secret(secret)
            conn.save(update_fields=["webhook_secret_encrypted", "updated_at"])
            return secret

        existing = ConfiguracionGeneral.get_text(WC_SIGNATURE_SECRET)
        if existing:
            return existing
        token = secrets.token_urlsafe(32)
        ConfiguracionGeneral.objects.update_or_create(
            configuracion=WC_SIGNATURE_SECRET,
            defaults={"valor_texto": token},
        )
        return token

    @classmethod
    def _normalize_webhook_delivery_base(cls, base: str) -> str:
        """
        Woo en Docker no alcanza ``localhost`` del host; usar host.docker.internal.
        Solo aplica con USE_DOCKER=yes (entorno local compose).
        """
        base = (base or "").strip().rstrip("/")
        if not base:
            return base
        use_docker = os.environ.get("USE_DOCKER", "").lower() in ("yes", "true", "1")
        if not use_docker:
            return base
        try:
            parsed = urlparse(base if "://" in base else f"http://{base}")
            host = (parsed.hostname or "").lower()
            if host not in ("localhost", "127.0.0.1"):
                return base
            port = parsed.port
            new_netloc = (
                f"host.docker.internal:{port}" if port else "host.docker.internal"
            )
            parsed = parsed._replace(netloc=new_netloc)
            out = urlunparse(parsed).rstrip("/")
            if out != base:
                logger.info(
                    "[WC_ORDER] api_url webhook normalizada para Docker: %r -> %r",
                    base,
                    out,
                )
            return out
        except Exception:
            return base

    @classmethod
    def _normalize_api_base_url(cls, base: str) -> str:
        """Asegura sufijo ``/api`` y advierte si parece URL de WordPress (:8080)."""
        base = (base or "").strip().rstrip("/")
        if not base:
            return base
        path_part = base.split("://", 1)[-1]
        if "/api" not in path_part and not path_part.endswith("/api"):
            base = f"{base}/api"
            logger.warning("[WC_ORDER] api_url sin /api — se normalizó a: %s", base)
        if ":8080" in base and ":8085" not in base:
            logger.warning(
                "[WC_ORDER] api_url apunta al puerto 8080 (típico de WooCommerce). "
                "Use el API del ERP, ej. http://host.docker.internal:8085/api"
            )
        return base

    @classmethod
    def _erp_public_url_from_env(cls) -> str:
        """settings + os.environ (compose env_file sin duplicar en settings)."""
        base = getattr(settings, "WOOCOMMERCE_ERP_PUBLIC_URL", None) or getattr(
            settings, "API_PUBLIC_URL", None
        )
        if base:
            return str(base).strip()
        base = os.environ.get("WOOCOMMERCE_ERP_PUBLIC_URL") or os.environ.get(
            "API_PUBLIC_URL", ""
        )
        return (base or "").strip()

    @classmethod
    def api_base_url(cls) -> str:
        base = cls._erp_public_url_from_env()
        if not base:
            base = ConfiguracionGeneral.get_text("api_url", default="")
        base = cls._normalize_webhook_delivery_base((base or "").strip())
        base = cls._normalize_api_base_url(base)
        if not base:
            raise WooCommerceConfigError(
                detail={
                    "message": "No está configurada la URL pública del ERP para webhooks",
                    "errors": [
                        {
                            "code": "WC_CFG_002",
                            "message": "Defina WOOCOMMERCE_ERP_PUBLIC_URL o api_url en configuración.",
                            "field": "api_url",
                        }
                    ],
                }
            )
        return base

    @classmethod
    def empresa_identificacion(cls) -> str:
        nit = (
            ConfiguracionGeneral.get_text("empresa_identificacion", default="") or ""
        ).strip()
        if nit:
            return nit
        try:
            from ewoa.core.middleware import get_current_empresa

            empresa = get_current_empresa()
            if empresa and getattr(empresa, "nit", None):
                return str(empresa.nit).strip()
        except Exception:
            pass
        return ""
