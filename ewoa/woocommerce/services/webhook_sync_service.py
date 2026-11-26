"""Registro de webhooks WooCommerce → ERP."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger("ewoa.woocommerce.order_webhook")

from ewoa.woocommerce.constants import (
    WEBHOOK_ORDER_CREATED_NAME,
    WEBHOOK_ORDER_CREATED_TOPIC,
    WEBHOOK_ORDER_DELIVERY_PATH,
    WEBHOOK_ORDER_UPDATED_NAME,
    WEBHOOK_ORDER_UPDATED_TOPIC,
)
from ewoa.woocommerce.models.sync_log import WooCommerceSyncOperacion
from ewoa.woocommerce.services.connection_service import ConnectionService
from ewoa.woocommerce.services.sync_log_service import SyncLogService
from ewoa.woocommerce.services.wc_client import WooCommerceClient
from ewoa.woocommerce.services.wc_config_service import WooCommerceConfigService


class WebhookSyncService:
    def __init__(self, client: Optional[WooCommerceClient] = None) -> None:
        self.client = client or WooCommerceClient()
        self.respuesta: Dict[str, Any] = {
            "webhooks_creados": 0,
            "webhooks_actualizados": 0,
            "webhooks_con_error": [],
        }

    def sincronizar(self, *, usuario_username: Optional[str] = None) -> Dict[str, Any]:
        ConnectionService.ensure_can_sync(transacciones=True)
        with SyncLogService.track(
            WooCommerceSyncOperacion.WEBHOOKS,
            parametros={},
            usuario_username=usuario_username,
        ) as log:
            crear, actualizar = self._clasificar()
            self._crear(crear)
            self._actualizar(actualizar)
            log.respuesta = self.respuesta
            return self.respuesta

    def _delivery_url(self) -> str:
        empresa = WooCommerceConfigService.empresa_identificacion()
        base = WooCommerceConfigService.api_base_url().rstrip("/")
        path = WEBHOOK_ORDER_DELIVERY_PATH
        if not path.endswith("/"):
            path = f"{path}/"
        query = f"?empresa={empresa}" if empresa else ""
        url = f"{base}{path}{query}"
        logger.info(
            "[WC_ORDER] URL webhook a registrar: %s (empresa=%r)",
            url,
            empresa,
        )
        return url

    def _webhook_payload(self) -> dict:
        raise NotImplementedError("Use _webhook_payload_for")

    def _webhook_payload_for(self, *, name: str, topic: str) -> dict:
        return {
            "name": name,
            "status": "active",
            "secret": WooCommerceConfigService.signature_secret(),
            "topic": topic,
            "delivery_url": self._delivery_url(),
        }

    def _webhook_specs(self) -> List[Dict[str, str]]:
        return [
            {"name": WEBHOOK_ORDER_CREATED_NAME, "topic": WEBHOOK_ORDER_CREATED_TOPIC},
            {"name": WEBHOOK_ORDER_UPDATED_NAME, "topic": WEBHOOK_ORDER_UPDATED_TOPIC},
        ]

    def _clasificar(
        self,
    ) -> tuple[List[Dict[str, str]], List[tuple[Dict[str, str], int]]]:
        existentes = self.client.list_webhooks()
        crear: List[Dict[str, str]] = []
        actualizar: List[tuple[Dict[str, str], int]] = []
        expected_url = self._delivery_url()

        for spec in self._webhook_specs():
            wh = next((w for w in existentes if w.get("name") == spec["name"]), None)
            if not wh:
                crear.append(spec)
                continue

            # Woo no devuelve el secret al listar; siempre actualizar para alinear
            # delivery_url, topic y secret con el ERP (evita firma HMAC inválida).
            topic_ok = wh.get("topic") == spec["topic"]
            status_ok = wh.get("status") == "active"
            url_ok = (wh.get("delivery_url") or "") == expected_url
            if not (topic_ok and status_ok and url_ok):
                logger.info(
                    "[WC_ORDER] Actualizar webhook id=%s name=%s (status=%s topic=%s url_actual=%r, url_esperada=%r)",
                    wh.get("id"),
                    spec["name"],
                    wh.get("status"),
                    wh.get("topic"),
                    wh.get("delivery_url"),
                    expected_url,
                )
            else:
                logger.info(
                    "[WC_ORDER] Re-sincronizar secret webhook id=%s name=%s",
                    wh.get("id"),
                    spec["name"],
                )
            actualizar.append((spec, int(wh["id"])))
        return crear, actualizar

    def _crear(self, specs: List[Dict[str, str]]) -> None:
        for spec in specs:
            payload = self._webhook_payload_for(name=spec["name"], topic=spec["topic"])
            result = self.client.create_webhook(payload)
            if result["status_code"] == 201:
                self.respuesta["webhooks_creados"] += 1
                logger.info(
                    "[WC_ORDER] Webhook creado: name=%s topic=%s delivery_url=%s",
                    payload["name"],
                    payload["topic"],
                    payload["delivery_url"],
                )
            else:
                body = result.get("body") or {}
                self.respuesta["webhooks_con_error"].append(
                    {
                        "nombre": payload["name"],
                        "error_code": result["status_code"],
                        "error_message": body.get("message", "Error desconocido"),
                    }
                )

    def _actualizar(self, items: List[tuple[Dict[str, str], int]]) -> None:
        for spec, webhook_id in items:
            payload = self._webhook_payload_for(name=spec["name"], topic=spec["topic"])
            result = self.client.update_webhook(webhook_id, payload)
            if result["status_code"] == 200:
                self.respuesta["webhooks_actualizados"] += 1
                logger.info(
                    "[WC_ORDER] Webhook reactivado id=%s name=%s topic=%s delivery_url=%s",
                    webhook_id,
                    payload["name"],
                    payload["topic"],
                    payload["delivery_url"],
                )
            else:
                body = result.get("body") or {}
                self.respuesta["webhooks_con_error"].append(
                    {
                        "nombre": payload["name"],
                        "error_code": result["status_code"],
                        "error_message": body.get("message", "Error desconocido"),
                    }
                )
