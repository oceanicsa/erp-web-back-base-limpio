"""Firma de enlaces públicos tienda virtual (sin mesa)."""

from __future__ import annotations

from django.core import signing

SALT = "facturacion-qr-tienda-v1"


def sign_tienda_link(*, empresa_id: int) -> str:
    return signing.dumps({"e": int(empresa_id)}, salt=SALT)


def unsign_tienda_link(sig: str) -> int:
    payload = signing.loads((sig or "").strip(), salt=SALT, max_age=None)
    return int(payload["e"])
