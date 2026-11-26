"""Tokens HMAC para endpoints públicos de marketing."""

from __future__ import annotations

import hashlib
import hmac
from typing import Optional

from django.conf import settings


def _secreto() -> str:
    custom = getattr(settings, "MARKETING_PUBLIC_TOKEN_SECRET", None)
    if custom:
        return str(custom)
    return settings.SECRET_KEY


def firmar_enlace_baja(email: str, empresa_id: int) -> str:
    mensaje = f"{(email or '').strip().lower()}:{int(empresa_id)}"
    return hmac.new(
        _secreto().encode("utf-8"),
        mensaje.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verificar_enlace_baja(email: str, empresa_id: int, token: Optional[str]) -> bool:
    if not token:
        return False
    esperado = firmar_enlace_baja(email, empresa_id)
    return hmac.compare_digest(esperado, str(token).strip())
