"""
Enlaza la BD del tenant en endpoints públicos de marketing (?empresa=id|nit).
"""

from __future__ import annotations

import logging
import re

from django.http import JsonResponse
from django.utils.deprecation import MiddlewareMixin

from ewoa.marketing.errors.errores_marketing import respuesta_error_marketing
from ewoa.marketing.services.public_tenant_service import (
    empresa_param_from_request,
    resolve_empresa_for_public_marketing,
)
from ewoa.pos_qr.services.tenant_context import bind_tenant_context_for_empresa

logger = logging.getLogger(__name__)

MARKETING_PUBLIC_TENANT_PATHS = (
    re.compile(r"^/api/marketing/public/baja/?$"),
    re.compile(r"^/api/marketing/public/o/[^/]+/?$"),
    re.compile(r"^/api/marketing/public/r/[^/]+/?$"),
    re.compile(r"^/api/marketing/webhooks/ses/?$"),
)


def _requiere_tenant_marketing(path: str) -> bool:
    return any(patron.match(path) for patron in MARKETING_PUBLIC_TENANT_PATHS)


class MarketingPublicTenantMiddleware(MiddlewareMixin):
    """
    Debe ir después de AuthenticationMiddleware y antes de DynamicDatabaseMiddleware.
    """

    def process_request(self, request):
        path = request.path or ""
        if not _requiere_tenant_marketing(path):
            return None

        param = empresa_param_from_request(request)
        if not param:
            return JsonResponse(
                respuesta_error_marketing(
                    "Indique el parámetro empresa (id o NIT del suscriptor).",
                    field="empresa",
                ),
                status=400,
            )

        empresa = resolve_empresa_for_public_marketing(param)
        if not empresa:
            return JsonResponse(
                respuesta_error_marketing(
                    f"No hay empresa activa para {param!r}.",
                    field="empresa",
                ),
                status=400,
            )

        try:
            bind_tenant_context_for_empresa(empresa)
        except ValueError as exc:
            logger.warning("marketing public: no se pudo enlazar tenant: %s", exc)
            return JsonResponse(
                respuesta_error_marketing(str(exc), field="empresa"),
                status=400,
            )

        request.marketing_public_empresa_id = empresa.id
        return None
