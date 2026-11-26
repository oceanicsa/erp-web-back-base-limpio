"""Construcción de respuestas JSON-RPC 2.0."""

from __future__ import annotations

from typing import Any

from ewoa.mcp.protocol.errores import ErrorMcp


def respuesta_ok(peticion_id: Any, resultado: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": peticion_id, "result": resultado}


def respuesta_error(peticion_id: Any, error: ErrorMcp) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": peticion_id, "error": error.a_dict()}
