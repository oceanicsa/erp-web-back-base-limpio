"""Registro de llamadas MCP en la bitácora de la empresa."""

from __future__ import annotations

import logging
from typing import Any

from ewoa.mcp.models import McpAuditEntry

logger = logging.getLogger(__name__)

_CLAVES_SENSIBLES = frozenset({"password", "token", "secret", "authorization"})


def _sanear(argumentos: dict[str, Any]) -> dict[str, Any]:
    return {
        clave: ("***" if clave.lower() in _CLAVES_SENSIBLES else valor)
        for clave, valor in argumentos.items()
    }


def registrar_llamada(
    usuario_id: int,
    empresa_id: int,
    client_id: str,
    tool: str,
    argumentos: dict[str, Any],
    filas_devueltas: int,
    duracion_ms: int,
    exitoso: bool,
    jti: str,
    mensaje_error: str = "",
) -> None:
    try:
        McpAuditEntry.objects.create(
            usuario_id=usuario_id,
            empresa_id=empresa_id,
            client_id=client_id,
            tool=tool,
            argumentos=_sanear(argumentos),
            filas_devueltas=filas_devueltas,
            duracion_ms=duracion_ms,
            exitoso=exitoso,
            mensaje_error=mensaje_error[:2000],
            jti=jti,
        )
    except Exception:
        # La bitácora nunca debe tumbar la respuesta al usuario.
        logger.exception("No se pudo registrar la llamada MCP a %s", tool)
