"""Enlaza tenant en webhook ERP Pyme (token en URL, patrón Wompi/QR)."""

from __future__ import annotations

import logging
import re

from django.http import JsonResponse
from django.utils.deprecation import MiddlewareMixin

from ewoa.contabilidad.models.erp_pyme_webhook_index import ErpPymeWebhookIndex
from ewoa.pos_qr.services.tenant_context import bind_tenant_context_for_empresa

logger = logging.getLogger("ewoa.contabilidad.erp_pyme_webhook")

ERP_PYME_WEBHOOK_PATH = re.compile(
    r"^/api/contabilidad/erp-pyme/webhook/(?P<webhook_token>[0-9a-f-]{36})/?$",
    re.IGNORECASE,
)


class ErpPymeWebhookTenantMiddleware(MiddlewareMixin):
    """Debe ir después de AuthenticationMiddleware y antes de DynamicDatabaseMiddleware."""

    def process_request(self, request):
        path = request.path or ""
        match = ERP_PYME_WEBHOOK_PATH.match(path)
        if not match:
            return None

        webhook_token = match.group("webhook_token").lower()
        index = (
            ErpPymeWebhookIndex.objects.using("default")
            .select_related("empresa")
            .filter(webhook_token=webhook_token)
            .first()
        )
        if index is None:
            logger.warning("[ERP_PYME] Webhook token desconocido: %s", webhook_token)
            return JsonResponse(
                {
                    "ok": False,
                    "message": "Token de webhook ERP Pyme no válido.",
                    "errors": [{"code": "ERPPYME_WH_001", "field": "webhook_token"}],
                },
                status=404,
            )

        bind_tenant_context_for_empresa(index.empresa)
        request.erp_pyme_webhook_token = webhook_token
        request.erp_pyme_webhook_empresa_id = index.empresa_id
        return None
