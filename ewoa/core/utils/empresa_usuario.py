"""
Empresa del usuario autenticado (sesión tenant).
"""

from __future__ import annotations

from rest_framework.request import Request


def empresa_id_desde_request(request: Request) -> int | None:
    raw = getattr(request.user, "empresa_id", None)
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None
