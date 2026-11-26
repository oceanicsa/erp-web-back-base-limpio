"""
Proxy HTTP hacia erp-web-admin-back para el front tenant (centro de pagos, etc.).

Evita mixed content cuando testing.oceanicunno.com (HTTPS) debe llamar al admin
testing en HTTP (admin.pymesoftware.co:4173). Solo activo si ADMIN_BACK_PROXY_ENABLED.
"""

from __future__ import annotations

import logging

import requests
from django.conf import settings
from django.http import HttpResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt

from ewoa.core.services.admin_api_client import _get_headers

logger = logging.getLogger(__name__)

ALLOWED_PREFIXES = (
    "transaccion_pago/",
    "centro-pagos/",
    "empresa_renovacion_plan/",
    "empresa_certificado_digital/",
    "internal/planes-folios/",
    "internal/planes-whatsapp-envios/",
    "internal/planes-ia-consultas/",
    "internal/empresa-comercial/",
    "internal/ciudades/",
    "internal/terminos/",
)

DEFAULT_TIMEOUT = 30


@method_decorator(csrf_exempt, name="dispatch")
class AdminBackProxyView(View):
    """Reenvía /api-admin/* → ADMIN_API_BASE_URL (servicio a servicio)."""

    def _forward(self, request, subpath: str) -> HttpResponse:
        if not getattr(settings, "ADMIN_BACK_PROXY_ENABLED", False):
            return HttpResponse(status=404)

        normalized = subpath.lstrip("/")
        if not any(normalized.startswith(prefix) for prefix in ALLOWED_PREFIXES):
            return HttpResponse(status=404)

        base = (getattr(settings, "ADMIN_API_BASE_URL", "") or "").rstrip("/")
        if not base:
            return HttpResponse("ADMIN_API_BASE_URL no configurado", status=503)

        url = f"{base}/{normalized}"
        query = request.META.get("QUERY_STRING", "")
        if query:
            url = f"{url}?{query}"

        headers = {"Accept": request.headers.get("Accept", "application/json")}

        service_token = (request.headers.get("X-Erp-Service-Token") or "").strip()
        auth_header = (request.headers.get("Authorization") or "").strip()
        if service_token:
            headers["X-Erp-Service-Token"] = service_token
            headers["Authorization"] = (
                auth_header
                if auth_header.lower().startswith("bearer ")
                else f"Bearer {service_token}"
            )
        elif auth_header:
            headers["Authorization"] = auth_header
            if auth_header.lower().startswith("bearer "):
                headers["X-Erp-Service-Token"] = auth_header.split(" ", 1)[1]
        else:
            headers.update(_get_headers())

        content_type = request.headers.get("Content-Type")
        if content_type:
            headers["Content-Type"] = content_type

        body = (
            request.body
            if request.method in ("POST", "PUT", "PATCH", "DELETE")
            else None
        )

        try:
            upstream = requests.request(
                request.method,
                url,
                headers=headers,
                data=body,
                timeout=DEFAULT_TIMEOUT,
                allow_redirects=False,
            )
        except requests.RequestException as exc:
            logger.warning("[AdminBackProxy] Error reenviando %s: %s", url, exc)
            return HttpResponse("Error al contactar admin-back", status=502)

        response = HttpResponse(
            upstream.content,
            status=upstream.status_code,
            content_type=upstream.headers.get("Content-Type", "application/json"),
        )
        return response

    def get(self, request, subpath: str) -> HttpResponse:
        return self._forward(request, subpath)

    def post(self, request, subpath: str) -> HttpResponse:
        return self._forward(request, subpath)

    def put(self, request, subpath: str) -> HttpResponse:
        return self._forward(request, subpath)

    def patch(self, request, subpath: str) -> HttpResponse:
        return self._forward(request, subpath)

    def delete(self, request, subpath: str) -> HttpResponse:
        return self._forward(request, subpath)
