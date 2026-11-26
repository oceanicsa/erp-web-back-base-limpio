"""Emisión y verificación de access tokens.

El token es un JWT RS256 firmado por el Authorization Server. Se verifica sin
consultar la base de datos, salvo la lista de revocación en Redis, que consulta
``ewoa.mcp.oauth.revocacion``.

La audiencia se compara contra ``MCP_RESOURCE_URL``: un token emitido para otro
recurso no vale aquí, que es lo que exige RFC 8707 para evitar que un servidor
intermedio reutilice tokens ajenos.
"""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

import jwt
from django.conf import settings

VIGENCIA_POR_DEFECTO = dt.timedelta(minutes=15)
_ALGORITMO = "RS256"


class TokenInvalido(Exception):
    pass


def emitir_access_token(
    usuario_id: int,
    empresa_id: int,
    client_id: str,
    scopes: frozenset[str],
    vigencia: dt.timedelta = VIGENCIA_POR_DEFECTO,
    audience: str | None = None,
) -> str:
    ahora = dt.datetime.now(dt.timezone.utc)
    claims = {
        "iss": settings.MCP_ISSUER_URL,
        "sub": str(usuario_id),
        "aud": audience or settings.MCP_RESOURCE_URL,
        "client_id": client_id,
        "empresa_id": empresa_id,
        "scope": " ".join(sorted(scopes)),
        "jti": str(uuid.uuid4()),
        "iat": ahora,
        "exp": ahora + vigencia,
    }
    return jwt.encode(claims, settings.MCP_JWT_PRIVATE_KEY, algorithm=_ALGORITMO)


def verificar_access_token(
    token: str, *, audience: str | None = None
) -> dict[str, Any]:
    try:
        return jwt.decode(
            token,
            settings.MCP_JWT_PUBLIC_KEY,
            algorithms=[_ALGORITMO],
            audience=audience or settings.MCP_RESOURCE_URL,
            issuer=settings.MCP_ISSUER_URL,
            options={"require": ["exp", "iat", "sub", "aud", "iss", "jti"]},
        )
    except jwt.PyJWTError as exc:
        raise TokenInvalido(str(exc)) from exc
