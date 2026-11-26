"""Revocación de conexiones OAuth MCP."""

from __future__ import annotations

import hashlib

from django.utils import timezone

from ewoa.mcp.models import McpConexion, McpRefreshToken


def _hash_refresh(en_claro: str) -> str:
    return hashlib.sha256(en_claro.encode("utf-8")).hexdigest()


def revocar_conexion(conexion: McpConexion) -> None:
    """Marca la conexión como revocada."""
    McpConexion.objects.filter(pk=conexion.pk, revocada_en__isnull=True).update(
        revocada_en=timezone.now()
    )


def revocar_por_refresh_token(en_claro: str) -> bool:
    """Revoca la conexión asociada a un refresh token. Devuelve False si no existe."""
    registro = (
        McpRefreshToken.objects.select_related("conexion")
        .filter(token_hash=_hash_refresh(en_claro))
        .first()
    )
    if registro is None:
        return False

    revocar_conexion(registro.conexion)
    return True
