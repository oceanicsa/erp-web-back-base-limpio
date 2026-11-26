"""Utilidades de fechas para tools MCP."""

from __future__ import annotations

from datetime import date
from typing import Any

from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.utils.date_utils import safe_parse_date


def parsear_fecha_argumento(valor: Any) -> date | None:
    if not valor:
        return None
    try:
        return safe_parse_date(str(valor).strip())
    except ValueError as error:
        raise ErrorMcp(
            CodigoError.PARAMETROS_INVALIDOS,
            f"Fecha inválida: {valor}. Use YYYY-MM-DD.",
        ) from error
