"""Canje del código de autorización por un access token.

Valida el verificador PKCE y el indicador de recurso (RFC 8707). El código se
borra de la caché en el primer canje: reutilizarlo es señal de robo.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging

from django.conf import settings
from django.db import transaction
from django.http import HttpRequest, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from ewoa.mcp.models import McpClient, McpConexion
from ewoa.mcp.oauth.autorizacion import PREFIJO_CACHE_CODIGO
from ewoa.mcp.oauth.jwt import VIGENCIA_POR_DEFECTO, emitir_access_token
from ewoa.mcp.oauth.refresh import (
    RefreshInvalido,
    canjear_refresh_token,
    emitir_refresh_token,
)
from ewoa.mcp.oauth.util import (
    leer_datos_oauth,
    normalizar_url_recurso,
    recurso_coincide,
    resolver_audience_token,
)
from ewoa.mcp.utils.cache_atomico import cache_pop

logger = logging.getLogger(__name__)


def _error(codigo: str, descripcion: str) -> JsonResponse:
    return JsonResponse({"error": codigo, "error_description": descripcion}, status=400)


def _desafio_de(verificador: str) -> str:
    resumen = hashlib.sha256(verificador.encode("ascii")).digest()
    return base64.urlsafe_b64encode(resumen).decode("ascii").rstrip("=")


def _respuesta_de_token(
    usuario_id: int,
    empresa_id: int,
    client_id: str,
    scopes: frozenset[str],
    refresh_token: str,
    resource_aud: str,
) -> JsonResponse:
    access_token = emitir_access_token(
        usuario_id=usuario_id,
        empresa_id=empresa_id,
        client_id=client_id,
        scopes=scopes,
        audience=resource_aud,
    )

    return JsonResponse(
        {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "Bearer",
            "expires_in": int(VIGENCIA_POR_DEFECTO.total_seconds()),
            "scope": " ".join(sorted(scopes)),
            "resource": resource_aud,
        }
    )


def _canjear_refresh(request: HttpRequest) -> JsonResponse:
    datos = leer_datos_oauth(request)
    client_id = datos.get("client_id", "")
    try:
        conexion, nuevo_refresh = canjear_refresh_token(
            datos.get("refresh_token", ""),
            client_id=client_id,
        )
    except RefreshInvalido as exc:
        return _error("invalid_grant", str(exc))

    aud = normalizar_url_recurso(
        conexion.resource_aud or settings.MCP_RESOURCE_URL
    )
    return _respuesta_de_token(
        usuario_id=conexion.usuario_id,
        empresa_id=conexion.empresa_id,
        client_id=conexion.cliente.client_id,
        scopes=conexion.scopes_como_conjunto(),
        refresh_token=nuevo_refresh,
        resource_aud=aud,
    )


@csrf_exempt
@require_POST
def emitir_token(request: HttpRequest) -> JsonResponse:
    datos = leer_datos_oauth(request)
    grant_type = datos.get("grant_type")

    if grant_type == "refresh_token":
        return _canjear_refresh(request)

    if grant_type != "authorization_code":
        return _error(
            "unsupported_grant_type",
            "Se admiten grant_type=authorization_code y grant_type=refresh_token.",
        )

    codigo = datos.get("code", "")
    clave = f"{PREFIJO_CACHE_CODIGO}{codigo}"
    concesion = cache_pop(clave)

    if concesion is None:
        return _error("invalid_grant", "El código no existe o ya venció.")

    if concesion["client_id"] != datos.get("client_id"):
        return _error("invalid_grant", "El código pertenece a otro cliente.")

    if concesion["redirect_uri"] != datos.get("redirect_uri"):
        return _error("invalid_grant", "La redirección no coincide con la autorizada.")

    verificador = datos.get("code_verifier", "")
    if not hmac.compare_digest(_desafio_de(verificador), concesion["code_challenge"]):
        return _error("invalid_grant", "El verificador PKCE no es correcto.")

    recurso = datos.get("resource")
    if recurso and not recurso_coincide(recurso):
        return _error("invalid_target", "El recurso solicitado no es este servidor.")

    try:
        cliente = McpClient.objects.get(client_id=concesion["client_id"], activo=True)
        scopes = frozenset(concesion["scopes"])

        resource_aud = resolver_audience_token(
            recurso=concesion.get("resource") or datos.get("resource"),
            scopes=scopes,
        )
        with transaction.atomic():
            conexion, _ = McpConexion.objects.update_or_create(
                usuario_id=concesion["usuario_id"],
                cliente=cliente,
                empresa_id=concesion["empresa_id"],
                resource_aud=resource_aud,
                defaults={
                    "scopes": " ".join(sorted(scopes)),
                    "ultimo_uso": timezone.now(),
                    "revocada_en": None,
                },
            )
            refresh_token = emitir_refresh_token(conexion)

        return _respuesta_de_token(
            usuario_id=concesion["usuario_id"],
            empresa_id=concesion["empresa_id"],
            client_id=cliente.client_id,
            scopes=scopes,
            refresh_token=refresh_token,
            resource_aud=resource_aud,
        )
    except Exception:
        logger.exception("Fallo al canjear código OAuth MCP")
        return JsonResponse(
            {
                "error": "server_error",
                "error_description": "No se pudo completar el canje del código.",
            },
            status=500,
        )
