"""
Enlaza la BD del tenant en webhooks WooCommerce usando ``?empresa={nit}``.
"""

from __future__ import annotations

import logging
import re

from django.http import JsonResponse
from django.utils.deprecation import MiddlewareMixin

from ewoa.woocommerce.services.tenant_context import bind_tenant_context_for_empresa_nit

logger = logging.getLogger("ewoa.woocommerce.order_webhook")

WOOCOMMERCE_WEBHOOK_PATH = re.compile(
    r"^/api/(?:ecommerce|woocommerce)/orders/webhook/?$"
)


class WooCommerceWebhookTenantMiddleware(MiddlewareMixin):
    """
    Debe ir después de AuthenticationMiddleware y antes de DynamicDatabaseMiddleware.
    """

    def process_request(self, request):
        path = request.path or ""
        if not WOOCOMMERCE_WEBHOOK_PATH.match(path):
            return None

        nit = (request.GET.get("empresa") or "").strip()
        if not nit:
            logger.warning("[WC_ORDER] Webhook sin parámetro empresa (NIT)")
            return JsonResponse(
                {
                    "ok": False,
                    "message": "Falta el parámetro query empresa (NIT del suscriptor).",
                    "errors": [{"code": "WC_WH_002", "field": "empresa"}],
                },
                status=400,
            )

        try:
            empresa = bind_tenant_context_for_empresa_nit(nit)
        except ValueError as exc:
            logger.error("[WC_ORDER] No se pudo enlazar tenant: %s", exc)
            return JsonResponse(
                {
                    "ok": False,
                    "message": str(exc),
                    "errors": [{"code": "WC_WH_003", "field": "empresa"}],
                },
                status=400,
            )

        request.woo_webhook_empresa_id = empresa.id
        request.woo_webhook_empresa_nit = nit
        return None
