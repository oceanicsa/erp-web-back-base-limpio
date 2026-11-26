"""Gestión de la conexión e-commerce (panel autogestionable)."""

from __future__ import annotations

import secrets
from typing import Any, Dict, Optional

from django.utils import timezone

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.woocommerce.errors import WooCommerceConfigError, WooCommerceError
from ewoa.woocommerce.models.connection import (
    EcommerceConnection,
    EcommerceConnectionStatus,
    EcommerceLastSyncStatus,
    EcommercePlatform,
)
from ewoa.woocommerce.models.sync_log import WooCommerceSyncLog
from ewoa.woocommerce.services.adapters.shopify_adapter import ShopifyPlatformAdapter
from ewoa.woocommerce.services.adapters.woocommerce_adapter import (
    WooCommercePlatformAdapter,
)
from ewoa.woocommerce.utils.store_url import (
    humanize_store_connection_error,
    normalize_store_url,
    resolve_query_string_auth,
)


class ConnectionService:
    """Gestión de conexión + clave ``api_url`` en ``configuracion`` (URLs webhooks)."""

    ERP_WEBHOOK_API_URL_CONFIG_KEY = "api_url"
    ERP_WEBHOOK_API_URL_MAX_LENGTH = 100

    _ADAPTERS = {
        EcommercePlatform.WOOCOMMERCE: WooCommercePlatformAdapter,
        EcommercePlatform.SHOPIFY: ShopifyPlatformAdapter,
    }

    @classmethod
    def get_adapter(cls, platform: str):
        adapter_cls = cls._ADAPTERS.get(platform)
        if not adapter_cls:
            raise WooCommerceError(
                detail={
                    "message": f"Plataforma no soportada: {platform}",
                    "errors": [{"code": "EC_PLAT_001", "field": "platform"}],
                }
            )
        return adapter_cls

    @classmethod
    def get_connection(cls) -> Optional[EcommerceConnection]:
        return EcommerceConnection.get_singleton()

    @classmethod
    def get_configured_api_base_url(cls) -> str:
        """Base URL `/api...` persistida para webhooks Woo (prioridad por debajo de settings)."""
        return ConfiguracionGeneral.get_text(
            cls.ERP_WEBHOOK_API_URL_CONFIG_KEY, default=""
        )

    @classmethod
    def set_configured_api_base_url(cls, raw: Optional[str]) -> None:
        from ewoa.woocommerce.services.wc_config_service import WooCommerceConfigService

        normalized = WooCommerceConfigService._normalize_webhook_delivery_base(
            ((raw or "") if raw is not None else "").strip()
        )
        if len(normalized) > cls.ERP_WEBHOOK_API_URL_MAX_LENGTH:
            raise WooCommerceConfigError(
                detail={
                    "message": f"api_url supera {cls.ERP_WEBHOOK_API_URL_MAX_LENGTH} caracteres.",
                    "errors": [{"code": "EC_CONN_008", "field": "api_url"}],
                }
            )
        if normalized:
            ConfiguracionGeneral.objects.update_or_create(
                configuracion=cls.ERP_WEBHOOK_API_URL_CONFIG_KEY,
                defaults={"valor_texto": normalized},
            )
        else:
            ConfiguracionGeneral.objects.filter(
                configuracion=cls.ERP_WEBHOOK_API_URL_CONFIG_KEY
            ).delete()

    @classmethod
    def get_status_payload(cls) -> Dict[str, Any]:
        conn = cls.get_connection()
        if not conn:
            return {
                "conectado": False,
                "status": EcommerceConnectionStatus.DISCONNECTED,
                "platform": None,
                "store_url": "",
                "sync_productos": False,
                "sync_terceros": False,
                "sync_transacciones": False,
                "sync_schedule_enabled": False,
                "sync_schedule_time": None,
                "last_sync_at": None,
                "last_sync_status": "",
                "last_sync_summary": {},
                "api_url": cls.get_configured_api_base_url(),
                "ultimo_log": None,
            }

        ultimo_log = (
            WooCommerceSyncLog.objects.order_by("-created_at")
            .values(
                "id",
                "operacion",
                "estado",
                "duracion_ms",
                "created_at",
                "error_mensaje",
            )
            .first()
        )
        return {
            "conectado": conn.status != EcommerceConnectionStatus.DISCONNECTED,
            "status": conn.status,
            "platform": conn.platform,
            "store_url": conn.store_url,
            "sync_productos": conn.sync_productos,
            "sync_terceros": conn.sync_terceros,
            "sync_transacciones": conn.sync_transacciones,
            "sync_schedule_enabled": conn.sync_schedule_enabled,
            "sync_schedule_time": (
                conn.sync_schedule_time.isoformat() if conn.sync_schedule_time else None
            ),
            "last_sync_at": (
                conn.last_sync_at.isoformat() if conn.last_sync_at else None
            ),
            "last_sync_status": conn.last_sync_status or "",
            "last_sync_summary": conn.last_sync_summary or {},
            "last_connection_test_at": (
                conn.last_connection_test_at.isoformat()
                if conn.last_connection_test_at
                else None
            ),
            "last_connection_test_ok": conn.last_connection_test_ok,
            "error_message": conn.error_message or "",
            "api_url": cls.get_configured_api_base_url(),
            "ultimo_log": ultimo_log,
        }

    @classmethod
    def test_connection(
        cls,
        *,
        platform: str,
        store_url: str,
        credentials: Dict[str, Any],
        query_string_auth: bool = False,
    ) -> Dict[str, Any]:
        adapter = cls.get_adapter(platform)
        store_url = normalize_store_url(store_url)
        if platform == EcommercePlatform.WOOCOMMERCE:
            query_string_auth = resolve_query_string_auth(store_url)
        try:
            result = adapter.test_connection(
                store_url,
                credentials,
                query_string_auth=query_string_auth,
            )
        except ValueError as exc:
            return {"ok": False, "message": str(exc)}
        except Exception as exc:
            return {"ok": False, "message": humanize_store_connection_error(exc)}
        return result

    @classmethod
    def save_connection(
        cls, data: Dict[str, Any], *, activate: bool = True
    ) -> EcommerceConnection:
        platform = data["platform"]
        store_url = normalize_store_url((data.get("store_url") or "").strip())
        credentials = data.get("credentials") or {}
        qsa = (
            resolve_query_string_auth(store_url)
            if platform == EcommercePlatform.WOOCOMMERCE
            else bool(data.get("query_string_auth", False))
        )

        test = cls.test_connection(
            platform=platform,
            store_url=store_url,
            credentials=credentials,
            query_string_auth=qsa,
        )
        if not test.get("ok"):
            raise WooCommerceConfigError(
                detail={
                    "message": test.get("message", "Conexión fallida"),
                    "errors": [{"code": "EC_CONN_001", "field": "credentials"}],
                }
            )

        conn = EcommerceConnection.get_or_create_singleton()
        conn.platform = platform
        conn.store_url = store_url.rstrip("/")
        conn.set_credentials(cls._normalize_credentials(platform, credentials))

        if not conn.get_webhook_secret():
            conn.set_webhook_secret(secrets.token_urlsafe(32))

        conn.sync_productos = bool(data.get("sync_productos", conn.sync_productos))
        conn.sync_terceros = bool(data.get("sync_terceros", conn.sync_terceros))
        conn.sync_transacciones = bool(
            data.get("sync_transacciones", conn.sync_transacciones)
        )
        conn.sync_schedule_enabled = bool(data.get("sync_schedule_enabled", False))
        conn.sync_schedule_time = data.get("sync_schedule_time")

        if data.get("batch_limit") is not None:
            conn.batch_limit = int(data["batch_limit"])
        if data.get("precio_numero") is not None:
            conn.precio_numero = int(data["precio_numero"])
        if "registrar_categorias_grupos" in data:
            conn.registrar_categorias_grupos = bool(data["registrar_categorias_grupos"])
        if data.get("bodegas_stock_ids") is not None:
            conn.bodegas_stock_ids = str(data["bodegas_stock_ids"] or "")
        if "pedido_tipo_documento_id" in data:
            conn.pedido_tipo_documento_id = data.get("pedido_tipo_documento_id")
        if "pedido_bodega_id" in data:
            conn.pedido_bodega_id = data.get("pedido_bodega_id")

        conn.last_connection_test_at = timezone.now()
        conn.last_connection_test_ok = True
        conn.error_message = ""

        if activate:
            conn.mark_connected()
        else:
            conn.status = EcommerceConnectionStatus.PAUSED
            conn.paused_at = timezone.now()

        if "api_url" in data:
            cls.set_configured_api_base_url(data.get("api_url"))

        conn.save()
        if activate and conn.sync_transacciones:
            cls._register_order_webhooks()
        return conn

    @classmethod
    def _register_order_webhooks(cls) -> None:
        """Crea/actualiza webhooks de pedidos en WooCommerce (sin acción manual en panel)."""
        from ewoa.woocommerce.services.webhook_sync_service import WebhookSyncService

        conn = cls.get_connection()
        if not conn or conn.platform != EcommercePlatform.WOOCOMMERCE:
            return
        if (
            conn.status != EcommerceConnectionStatus.ACTIVE
            or not conn.sync_transacciones
        ):
            return
        result = WebhookSyncService().sincronizar()
        errores = result.get("webhooks_con_error") or []
        if errores:
            raise WooCommerceConfigError(
                detail={
                    "message": (
                        "No se pudieron registrar los avisos de pedidos en la tienda. "
                        "Revise la URL pública del ERP y los permisos REST API."
                    ),
                    "errors": errores,
                }
            )

    @classmethod
    def update_settings(cls, data: Dict[str, Any]) -> EcommerceConnection:
        conn = EcommerceConnection.get_or_create_singleton()
        if conn.status == EcommerceConnectionStatus.DISCONNECTED:
            raise WooCommerceConfigError(
                detail={
                    "message": "No hay conexión activa. Configure y pruebe la tienda primero.",
                    "errors": [{"code": "EC_CONN_002"}],
                }
            )

        for field in (
            "sync_productos",
            "sync_terceros",
            "sync_transacciones",
            "sync_schedule_enabled",
            "registrar_categorias_grupos",
        ):
            if field in data:
                setattr(conn, field, bool(data[field]))

        if "sync_schedule_time" in data:
            conn.sync_schedule_time = data["sync_schedule_time"]
        if data.get("batch_limit") is not None:
            conn.batch_limit = int(data["batch_limit"])
        if data.get("precio_numero") is not None:
            conn.precio_numero = int(data["precio_numero"])
        if data.get("bodegas_stock_ids") is not None:
            conn.bodegas_stock_ids = str(data["bodegas_stock_ids"] or "")
        if "pedido_tipo_documento_id" in data:
            conn.pedido_tipo_documento_id = data.get("pedido_tipo_documento_id")
        if "pedido_bodega_id" in data:
            conn.pedido_bodega_id = data.get("pedido_bodega_id")

        api_url_changed = "api_url" in data
        transacciones_on = "sync_transacciones" in data and bool(
            data["sync_transacciones"]
        )

        if "api_url" in data:
            cls.set_configured_api_base_url(data.get("api_url"))

        conn.save()
        if conn.sync_transacciones and conn.status == EcommerceConnectionStatus.ACTIVE:
            if api_url_changed or transacciones_on:
                cls._register_order_webhooks()
        return conn

    @classmethod
    def pause(cls) -> EcommerceConnection:
        conn = cls._require_connection()
        conn.mark_paused()
        conn.save(update_fields=["status", "paused_at", "updated_at"])
        return conn

    @classmethod
    def activate(cls) -> EcommerceConnection:
        conn = cls._require_connection()
        if not conn.store_url or not conn.credentials_encrypted:
            raise WooCommerceConfigError(
                detail={
                    "message": "No hay credenciales guardadas.",
                    "errors": [{"code": "EC_CONN_003"}],
                }
            )
        creds = conn.get_credentials()
        test = cls.test_connection(
            platform=conn.platform,
            store_url=conn.store_url,
            credentials=creds,
        )
        if not test.get("ok"):
            conn.status = EcommerceConnectionStatus.ERROR
            conn.error_message = test.get("message", "")
            conn.save(update_fields=["status", "error_message", "updated_at"])
            raise WooCommerceConfigError(detail={"message": conn.error_message})

        conn.mark_connected()
        conn.last_connection_test_at = timezone.now()
        conn.last_connection_test_ok = True
        conn.save()
        if conn.sync_transacciones:
            cls._register_order_webhooks()
        return conn

    @classmethod
    def disconnect(cls) -> EcommerceConnection:
        conn = EcommerceConnection.get_or_create_singleton()
        conn.mark_disconnected()
        conn.save()
        return conn

    @classmethod
    def ensure_can_sync(
        cls,
        *,
        productos: bool = False,
        terceros: bool = False,
        transacciones: bool = False,
    ) -> EcommerceConnection:
        conn = cls._require_operational()
        if productos and not conn.sync_productos:
            raise WooCommerceError(
                detail={"message": "La sincronización de productos está desactivada."}
            )
        if terceros and not conn.sync_terceros:
            raise WooCommerceError(
                detail={"message": "La sincronización de terceros está desactivada."}
            )
        if transacciones and not conn.sync_transacciones:
            raise WooCommerceError(
                detail={
                    "message": "La sincronización de transacciones está desactivada."
                }
            )
        return conn

    @classmethod
    def mark_sync_finished(
        cls, conn: EcommerceConnection, summary: Dict[str, Any], *, ok: bool = True
    ) -> None:
        conn.last_sync_at = timezone.now()
        conn.last_sync_status = (
            EcommerceLastSyncStatus.SUCCESS if ok else EcommerceLastSyncStatus.ERROR
        )
        conn.last_sync_summary = summary
        if not ok:
            conn.status = EcommerceConnectionStatus.ERROR
            conn.error_message = summary.get("message", "Error en sincronización")
        conn.save(
            update_fields=[
                "last_sync_at",
                "last_sync_status",
                "last_sync_summary",
                "status",
                "error_message",
                "updated_at",
            ]
        )

    @classmethod
    def _require_connection(cls) -> EcommerceConnection:
        conn = cls.get_connection()
        if not conn or conn.status == EcommerceConnectionStatus.DISCONNECTED:
            raise WooCommerceConfigError(
                detail={
                    "message": "Integración e-commerce no configurada.",
                    "errors": [
                        {
                            "code": "EC_CONN_004",
                            "solution": "Conecte su tienda desde el panel.",
                        }
                    ],
                }
            )
        return conn

    @classmethod
    def _require_operational(cls) -> EcommerceConnection:
        conn = cls._require_connection()
        if conn.status == EcommerceConnectionStatus.PAUSED:
            raise WooCommerceError(
                detail={
                    "message": "La integración está pausada. Actívela para sincronizar."
                }
            )
        if not conn.is_operational():
            raise WooCommerceConfigError(
                detail={"message": "La conexión no está activa."}
            )
        return conn

    @staticmethod
    def _normalize_credentials(
        platform: str, credentials: Dict[str, Any]
    ) -> Dict[str, Any]:
        if platform == EcommercePlatform.WOOCOMMERCE:
            return {
                "consumer_key": (credentials.get("consumer_key") or "").strip(),
                "consumer_secret": (credentials.get("consumer_secret") or "").strip(),
            }
        if platform == EcommercePlatform.SHOPIFY:
            return {
                "api_key": (credentials.get("api_key") or "").strip(),
                "api_secret": (credentials.get("api_secret") or "").strip(),
                "access_token": (credentials.get("access_token") or "").strip(),
            }
        return credentials
