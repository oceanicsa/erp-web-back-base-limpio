"""Utilidades compartidas del flujo OAuth MCP."""

from __future__ import annotations

import json
from urllib.parse import urlparse

from django.conf import settings
from django.http import HttpRequest


def normalizar_url_recurso(url: str) -> str:
    return url.strip().rstrip("/")


def recursos_mcp_registrados() -> frozenset[str]:
    urls = [settings.MCP_RESOURCE_URL]
    oceanic = getattr(settings, "MCP_OCEANIC_RESOURCE_URL", "") or ""
    if oceanic.strip():
        urls.append(oceanic)
    return frozenset(normalizar_url_recurso(u) for u in urls)


def recurso_coincide(solicitado: str) -> bool:
    return normalizar_url_recurso(solicitado) in recursos_mcp_registrados()


def resolver_audience_token(*, recurso: str | None, scopes: frozenset[str]) -> str:
    """Elige la audiencia del JWT según el recurso RFC 8707 o los scopes."""
    from ewoa.mcp.constants import SCOPES_SOPORTADOS

    if recurso and recurso_coincide(recurso):
        return normalizar_url_recurso(recurso)
    oceanic_raw = getattr(settings, "MCP_OCEANIC_RESOURCE_URL", "") or ""
    oceanic = normalizar_url_recurso(oceanic_raw) if oceanic_raw.strip() else ""
    lectura = normalizar_url_recurso(settings.MCP_RESOURCE_URL)
    if recurso:
        pedido = normalizar_url_recurso(recurso)
        if pedido == oceanic and oceanic:
            return oceanic
        if pedido == lectura:
            return lectura
    if scopes - SCOPES_SOPORTADOS and oceanic:
        return oceanic
    return lectura


def url_metadata_recurso_protegido() -> str:
    """URL RFC 9728 para ``MCP_RESOURCE_URL`` (incluye sufijo de path si aplica)."""
    parsed = urlparse(settings.MCP_RESOURCE_URL)
    base = f"{parsed.scheme}://{parsed.netloc}"
    path = parsed.path.strip("/")
    if path:
        return f"{base}/.well-known/oauth-protected-resource/{path}"
    return f"{base}/.well-known/oauth-protected-resource"


def leer_datos_oauth(request: HttpRequest) -> dict[str, str]:
    """Lee cuerpo form-urlencoded o JSON (ChatGPT y otros clientes usan ambos)."""
    content_type = (request.content_type or "").split(";", 1)[0].strip().lower()

    if content_type == "application/json":
        try:
            cuerpo = json.loads(request.body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}
        if not isinstance(cuerpo, dict):
            return {}
        return {str(k): "" if v is None else str(v) for k, v in cuerpo.items()}

    return {k: str(v) for k, v in request.POST.items()}
