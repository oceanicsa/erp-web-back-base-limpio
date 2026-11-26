"""Lista de tokens revocados.

El access token se verifica sin tocar la base de datos, así que la revocación
inmediata necesita una lista aparte. Se guarda en la caché de Redis con la misma
vigencia máxima del token: pasado ese punto el token expira solo.
"""

from __future__ import annotations

from typing import Any

from django.core.cache import cache

from ewoa.mcp.oauth.jwt import VIGENCIA_POR_DEFECTO, TokenInvalido
from ewoa.mcp.oauth.jwt import verificar_access_token as _verificar_firma

PREFIJO_REVOCADO = "mcp:revocado:"


def revocar_jti(jti: str) -> None:
    cache.set(
        f"{PREFIJO_REVOCADO}{jti}",
        True,
        timeout=int(VIGENCIA_POR_DEFECTO.total_seconds()),
    )


def esta_revocado(jti: str) -> bool:
    return bool(cache.get(f"{PREFIJO_REVOCADO}{jti}"))


def verificar_access_token(token: str) -> dict[str, Any]:
    """Verifica la firma y además que el token no esté revocado."""
    claims = _verificar_firma(token)

    if esta_revocado(claims["jti"]):
        raise TokenInvalido("El token fue revocado.")

    return claims
