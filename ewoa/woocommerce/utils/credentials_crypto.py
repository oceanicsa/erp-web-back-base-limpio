"""Cifrado Fernet para credenciales de plataformas e-commerce."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any, Dict

from cryptography.fernet import Fernet
from django.conf import settings


@lru_cache(maxsize=1)
def _get_fernet() -> Fernet:
    key = settings.FERNET_KEY
    if isinstance(key, str):
        key = key.encode()
    return Fernet(key)


def encrypt_credentials(payload: Dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return _get_fernet().encrypt(raw).decode("utf-8")


def decrypt_credentials(token: str) -> Dict[str, Any]:
    if not token:
        return {}
    raw = _get_fernet().decrypt(token.encode("utf-8"))
    data = json.loads(raw.decode("utf-8"))
    return data if isinstance(data, dict) else {}
