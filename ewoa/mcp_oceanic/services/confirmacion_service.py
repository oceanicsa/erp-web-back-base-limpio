"""Tokens de confirmación para escrituras MCP (Redis)."""

from __future__ import annotations

import json
import secrets
from typing import Any

from django.core.cache import cache

from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.mcp_oceanic.constants import (
    PREFIJO_CACHE_CONFIRMACION,
    VIGENCIA_CONFIRMACION_SEGUNDOS,
)


def emitir_token_confirmacion(
    *,
    usuario_id: int,
    tool: str,
    payload: dict[str, Any],
) -> str:
    token = secrets.token_urlsafe(24)
    cache.set(
        f"{PREFIJO_CACHE_CONFIRMACION}{token}",
        {
            "usuario_id": usuario_id,
            "tool": tool,
            "payload": payload,
        },
        timeout=VIGENCIA_CONFIRMACION_SEGUNDOS,
    )
    return token


def consumir_token_confirmacion(
    *, usuario_id: int, tool: str, token: str
) -> dict[str, Any]:
    clave = f"{PREFIJO_CACHE_CONFIRMACION}{token}"
    datos = cache.get(clave)
    if not datos:
        raise ErrorMcp(
            CodigoError.PARAMETROS_INVALIDOS,
            "El token de confirmación no existe o venció.",
        )
    if datos.get("usuario_id") != usuario_id or datos.get("tool") != tool:
        raise ErrorMcp(
            CodigoError.PERMISO_DENEGADO,
            "El token de confirmación no corresponde a esta acción.",
        )
    cache.delete(clave)
    payload = datos.get("payload")
    if not isinstance(payload, dict):
        raise ErrorMcp(
            CodigoError.ERROR_INTERNO,
            "El token de confirmación está corrupto.",
        )
    return payload


def serializar_preview(preview: dict[str, Any]) -> dict[str, Any]:
    """Copia JSON-safe para structuredContent."""
    try:
        return json.loads(json.dumps(preview, default=str))
    except (TypeError, ValueError):
        return {"preview": str(preview)}
