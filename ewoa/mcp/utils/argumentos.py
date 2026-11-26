"""Normalización y validación de argumentos de tools MCP."""

from __future__ import annotations

from typing import Any

from ewoa.mcp.constants import LIMITE_FILAS_MAXIMO, LIMITE_FILAS_POR_DEFECTO
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp


def _error_parametro(mensaje: str) -> ErrorMcp:
    return ErrorMcp(CodigoError.PARAMETROS_INVALIDOS, mensaje)


def parsear_entero(
    valor: Any,
    *,
    nombre: str,
    minimo: int | None = None,
    maximo: int | None = None,
) -> int:
    if valor is None or valor == "":
        raise _error_parametro(f"{nombre} es obligatorio.")

    try:
        numero = int(valor)
    except (TypeError, ValueError) as error:
        raise _error_parametro(f"{nombre} debe ser un entero.") from error

    if minimo is not None and numero < minimo:
        raise _error_parametro(f"{nombre} debe ser mayor o igual a {minimo}.")
    if maximo is not None and numero > maximo:
        raise _error_parametro(f"{nombre} no puede superar {maximo}.")

    return numero


def parsear_entero_opcional(
    valor: Any,
    *,
    nombre: str,
    minimo: int | None = None,
    maximo: int | None = None,
) -> int | None:
    if valor is None or valor == "":
        return None
    return parsear_entero(valor, nombre=nombre, minimo=minimo, maximo=maximo)


def normalizar_offset(valor: Any) -> int:
    if valor is None or valor == "":
        return 0
    return parsear_entero(valor, nombre="offset", minimo=0)


def normalizar_limite(
    valor: Any,
    *,
    default: int = LIMITE_FILAS_POR_DEFECTO,
    maximo: int = LIMITE_FILAS_MAXIMO,
) -> int:
    if valor is None or valor == "":
        limite = default
    else:
        limite = parsear_entero(valor, nombre="limite", minimo=1, maximo=maximo)
    return min(limite, maximo)


def normalizar_id_obligatorio(valor: Any, *, nombre: str) -> int:
    return parsear_entero(valor, nombre=nombre, minimo=1)
