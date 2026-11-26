"""Contador de ventana fija sobre la caché de Redis.

Una ventana fija basta para lo que se busca: frenar bucles de reintento de un
asistente. No pretende ser un limitador exacto bajo concurrencia extrema.
"""

from __future__ import annotations

from django.core.cache import cache

from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp

PREFIJO = "mcp:cupo:"

LIMITE_POR_TOKEN = 60
LIMITE_POR_EMPRESA = 600
VENTANA_SEGUNDOS = 60


def consumir_cupo(clave: str, limite: int, ventana_segundos: int) -> None:
    clave_completa = f"{PREFIJO}{clave}"
    cache.add(clave_completa, 0, timeout=ventana_segundos)

    try:
        usado = cache.incr(clave_completa)
    except ValueError:
        cache.set(clave_completa, 1, timeout=ventana_segundos)
        usado = 1

    if usado > limite:
        raise ErrorMcp(
            CodigoError.LIMITE_EXCEDIDO,
            f"Se superó el límite de {limite} solicitudes por "
            f"{ventana_segundos} segundos. Espera antes de reintentar.",
            datos={"reintentar_en_segundos": ventana_segundos},
        )
