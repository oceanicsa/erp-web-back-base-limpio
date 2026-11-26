"""Refresh tokens rotativos con detección de reuso.

Se guarda el hash SHA-256, nunca el valor en claro. Cada canje invalida el token
presentado y emite uno nuevo. Si llega un token ya consumido, se asume que fue
robado: se revoca la conexión completa, porque no hay forma de distinguir al
legítimo del atacante.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import secrets

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ewoa.mcp.models import McpConexion, McpRefreshToken


class RefreshInvalido(Exception):
    pass


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _vigencia() -> dt.timedelta:
    return dt.timedelta(days=getattr(settings, "MCP_REFRESH_TOKEN_DIAS", 30))


def emitir_refresh_token(conexion: McpConexion) -> str:
    en_claro = secrets.token_urlsafe(48)

    McpRefreshToken.objects.create(
        conexion=conexion,
        token_hash=_hash(en_claro),
        expira_en=timezone.now() + _vigencia(),
    )

    return en_claro


def canjear_refresh_token(
    en_claro: str, *, client_id: str | None = None
) -> tuple[McpConexion, str]:
    registro = (
        McpRefreshToken.objects.select_related("conexion__cliente")
        .filter(token_hash=_hash(en_claro))
        .first()
    )

    if registro is None:
        raise RefreshInvalido("El refresh token no existe.")

    conexion = registro.conexion

    if client_id is not None and conexion.cliente.client_id != client_id:
        raise RefreshInvalido("El refresh token pertenece a otro cliente.")

    if registro.fue_consumido:
        _revocar_conexion_por_reuso(conexion)
        raise RefreshInvalido(
            "El refresh token ya fue usado. La conexión se revocó por seguridad."
        )

    if not conexion.esta_activa:
        raise RefreshInvalido("La conexión fue revocada.")

    if registro.expira_en <= timezone.now():
        raise RefreshInvalido("El refresh token venció.")

    conexion_id_reuso: int | None = None

    with transaction.atomic():
        registro = (
            McpRefreshToken.objects.select_for_update()
            .select_related("conexion")
            .get(pk=registro.pk)
        )
        conexion = registro.conexion

        if registro.fue_consumido:
            conexion_id_reuso = conexion.pk
        elif not conexion.esta_activa:
            raise RefreshInvalido("La conexión fue revocada.")
        elif registro.expira_en <= timezone.now():
            raise RefreshInvalido("El refresh token venció.")
        else:
            nuevo_en_claro = secrets.token_urlsafe(48)
            nuevo = McpRefreshToken.objects.create(
                conexion=conexion,
                token_hash=_hash(nuevo_en_claro),
                expira_en=timezone.now() + _vigencia(),
            )

            registro.consumido_en = timezone.now()
            registro.reemplazado_por = nuevo
            registro.save(update_fields=["consumido_en", "reemplazado_por"])

            conexion.ultimo_uso = timezone.now()
            conexion.save(update_fields=["ultimo_uso"])

            return conexion, nuevo_en_claro

    _revocar_conexion_por_reuso(McpConexion.objects.get(pk=conexion_id_reuso))
    raise RefreshInvalido(
        "El refresh token ya fue usado. La conexión se revocó por seguridad."
    )


def _revocar_conexion_por_reuso(conexion: McpConexion) -> None:
    with transaction.atomic():
        McpConexion.objects.filter(pk=conexion.pk, revocada_en__isnull=True).update(
            revocada_en=timezone.now()
        )
