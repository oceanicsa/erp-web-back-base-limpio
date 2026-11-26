"""Firma de enlaces públicos QR por mesa (sin exponer token en el código impreso)."""

from __future__ import annotations

from django.core import signing

SALT = "pos-qr-mesa-v1"


def sign_mesa_link(*, empresa_id: int, mesa_id: int) -> str:
    return signing.dumps({"e": int(empresa_id), "m": int(mesa_id)}, salt=SALT)


def unsign_mesa_link(sig: str) -> tuple[int, int]:
    payload = signing.loads((sig or "").strip(), salt=SALT, max_age=None)
    return int(payload["e"]), int(payload["m"])
