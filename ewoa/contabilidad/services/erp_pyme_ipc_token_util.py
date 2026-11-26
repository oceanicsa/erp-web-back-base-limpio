"""Utilidades token IPC webhook ERP Pyme."""

from __future__ import annotations

import hashlib
import secrets
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ewoa.contabilidad.models.erp_pyme_integracion_config import (
        ErpPymeIntegracionConfig,
    )


def generar_ipc_token() -> str:
    """Token Bearer que Oceanic envía en Pasarela_Token_Notificar_Entrega."""
    return secrets.token_urlsafe(32)


def hash_ipc_token(token: str) -> str:
    """SHA-256 del Bearer token para índice global en BD default."""
    return hashlib.sha256((token or "").strip().encode("utf-8")).hexdigest()


def extraer_bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    partes = authorization.strip().split(None, 1)
    if len(partes) != 2 or partes[0].lower() != "bearer":
        return None
    token = partes[1].strip()
    return token or None


def validar_ipc_token_config(
    config: ErpPymeIntegracionConfig,
    authorization: str | None,
) -> tuple[bool, str]:
    """Valida Authorization Bearer contra el token IPC del tenant."""
    esperado = config.obtener_ipc_token()
    if not esperado:
        return False, "ipc_token_no_configurado"

    proporcionado = extraer_bearer_token(authorization)
    if not proporcionado:
        return False, "authorization_requerido"

    if not secrets.compare_digest(proporcionado, esperado):
        return False, "ipc_token_invalido"

    return True, ""
