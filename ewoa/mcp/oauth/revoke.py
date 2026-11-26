"""Revocación de tokens (RFC 7009)."""

from __future__ import annotations

import logging

from django.http import HttpRequest, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from ewoa.mcp.models import McpConexion
from ewoa.mcp.oauth.jwt import TokenInvalido
from ewoa.mcp.oauth.revocacion import revocar_jti, verificar_access_token
from ewoa.mcp.oauth.revocacion_conexion import (
    revocar_conexion,
    revocar_por_refresh_token,
)
from ewoa.mcp.oauth.util import leer_datos_oauth

logger = logging.getLogger(__name__)


@csrf_exempt
@require_POST
def revocar_token(request: HttpRequest) -> HttpResponse:
    """Invalida access o refresh token. Siempre responde 200 (RFC 7009)."""
    datos = leer_datos_oauth(request)
    token = (datos.get("token") or "").strip()
    token_type_hint = (datos.get("token_type_hint") or "").strip().lower()

    if not token:
        return HttpResponse(status=200)

    if token_type_hint == "refresh_token":
        revocar_por_refresh_token(token)
        return HttpResponse(status=200)

    try:
        claims = verificar_access_token(token)
        revocar_jti(claims["jti"])
        conexion = (
            McpConexion.objects.filter(
                usuario_id=int(claims["sub"]),
                cliente__client_id=claims.get("client_id", ""),
                empresa_id=int(claims["empresa_id"]),
                revocada_en__isnull=True,
            )
            .select_related("cliente")
            .first()
        )
        if conexion is not None:
            revocar_conexion(conexion)
    except TokenInvalido:
        if revocar_por_refresh_token(token):
            pass
        else:
            logger.debug("Revocación ignorada: token inválido o ya expirado.")

    return HttpResponse(status=200)
