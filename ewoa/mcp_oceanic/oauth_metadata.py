"""Metadatos OAuth del recurso MCP Oceanic IA."""

from __future__ import annotations

from django.conf import settings
from django.http import JsonResponse

from ewoa.mcp.oauth.util import normalizar_url_recurso
from ewoa.mcp_oceanic.constants import SCOPES_SOPORTADOS


def _url_metadata_oceanic() -> str:
    base = settings.MCP_OCEANIC_ISSUER_URL.rstrip("/")
    path = normalizar_url_recurso(settings.MCP_OCEANIC_RESOURCE_URL).split("/", 3)
    sufijo = ""
    if len(path) > 3:
        sufijo = f"/{path[-1]}" if path[-1] else ""
    elif settings.MCP_OCEANIC_RESOURCE_URL.count("/") >= 3:
        from urllib.parse import urlparse

        parsed = urlparse(settings.MCP_OCEANIC_RESOURCE_URL)
        if parsed.path.strip("/"):
            sufijo = f"/{parsed.path.strip('/')}"
    return f"{base}/.well-known/oauth-protected-resource{sufijo}"


def recurso_protegido_oceanic(_request) -> JsonResponse:
    return JsonResponse(
        {
            "resource": settings.MCP_OCEANIC_RESOURCE_URL,
            "authorization_servers": [settings.MCP_OCEANIC_ISSUER_URL],
            "scopes_supported": sorted(SCOPES_SOPORTADOS),
            "bearer_methods_supported": ["header"],
            "resource_documentation": _url_metadata_oceanic(),
        }
    )
