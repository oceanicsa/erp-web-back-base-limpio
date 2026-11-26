"""Registro dinámico de clientes (RFC 7591).

El protocolo MCP marcó DCR como obsoleto en favor de Client ID Metadata
Documents, pero los clientes comerciales todavía dependen de él, así que se
implementa mientras tanto.

Solo se aceptan redirecciones HTTPS, salvo para clientes nativos, que necesitan
localhost porque abren un servidor efímero en la máquina del usuario.
"""

from __future__ import annotations

import json
import secrets
from urllib.parse import urlparse

from django.core.cache import cache
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from ewoa.mcp.models import McpClient

PREFIJO_THROTTLE_DCR = "mcp:dcr:"
LIMITE_DCR_POR_IP = 10
VENTANA_DCR_SEGUNDOS = 3600

_HOSTS_LOCALES = {"localhost", "127.0.0.1", "::1"}


def _error(codigo: str, descripcion: str, estado: int = 400) -> JsonResponse:
    return JsonResponse(
        {"error": codigo, "error_description": descripcion}, status=estado
    )


def _redireccion_es_valida(uri: str, application_type: str) -> bool:
    partes = urlparse(uri)

    if partes.scheme == "https":
        return True

    if application_type == "native" and partes.hostname in _HOSTS_LOCALES:
        return True

    return False


def _throttle_dcr(request: HttpRequest) -> JsonResponse | None:
    ip = request.META.get("REMOTE_ADDR", "desconocida")
    clave = f"{PREFIJO_THROTTLE_DCR}{ip}"
    cache.add(clave, 0, timeout=VENTANA_DCR_SEGUNDOS)
    try:
        usado = cache.incr(clave)
    except ValueError:
        cache.set(clave, 1, timeout=VENTANA_DCR_SEGUNDOS)
        usado = 1

    if usado > LIMITE_DCR_POR_IP:
        return _error(
            "invalid_client_metadata",
            "Demasiados registros de cliente. Intenta más tarde.",
            estado=429,
        )
    return None


@csrf_exempt
@require_POST
def registrar_cliente(request: HttpRequest) -> JsonResponse:
    limite = _throttle_dcr(request)
    if limite is not None:
        return limite

    try:
        cuerpo = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _error("invalid_client_metadata", "El cuerpo no es JSON válido.")

    nombre = (cuerpo.get("client_name") or "").strip()
    redirect_uris = cuerpo.get("redirect_uris")
    application_type = cuerpo.get("application_type") or "web"

    if not isinstance(redirect_uris, list) or not all(
        isinstance(uri, str) for uri in redirect_uris
    ):
        return _error(
            "invalid_client_metadata",
            "redirect_uris debe ser una lista de URIs.",
        )

    if application_type not in {"web", "native"}:
        return _error(
            "invalid_client_metadata",
            "application_type inválido.",
        )

    if not nombre or not redirect_uris:
        return _error(
            "invalid_client_metadata",
            "Se requieren 'client_name' y al menos una 'redirect_uris'.",
        )

    for uri in redirect_uris:
        if not _redireccion_es_valida(uri, application_type):
            return _error(
                "invalid_redirect_uri",
                f"La redirección '{uri}' no está permitida para un cliente "
                f"'{application_type}'.",
            )

    cliente = McpClient.objects.create(
        client_id=secrets.token_urlsafe(24),
        nombre=nombre[:150],
        redirect_uris=" ".join(redirect_uris),
        application_type=application_type,
    )

    return JsonResponse(
        {
            "client_id": cliente.client_id,
            "client_name": cliente.nombre,
            "redirect_uris": redirect_uris,
            "application_type": cliente.application_type,
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        },
        status=201,
    )
