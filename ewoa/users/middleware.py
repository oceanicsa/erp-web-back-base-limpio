"""Respuesta 401 cuando la sesión fue invalidada por inicio de sesión en otro lugar."""

from __future__ import annotations

from django.http import JsonResponse

from ewoa.users.session_revocation import (
    SESSION_REVOKED_SESSION_KEY,
    SESSION_STARTED_ELSEWHERE_CODE,
)


def _normalized_path(path: str) -> str:
    p = path or ""
    if not p.endswith("/"):
        p = f"{p}/"
    return p


def _is_under_api_auth(path: str) -> bool:
    """Rutas /api/auth/* deben poder ejecutarse aunque la sesión lleve marca de revocación."""
    return _normalized_path(path).startswith("/api/auth/")


class RevokedSessionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            return self.get_response(request)

        if _is_under_api_auth(request.path or ""):
            return self.get_response(request)

        detail = request.session.get(SESSION_REVOKED_SESSION_KEY)
        if not detail:
            return self.get_response(request)

        request.session.pop(SESSION_REVOKED_SESSION_KEY, None)
        try:
            request.session.save()
        except Exception:
            pass

        return JsonResponse(
            {
                "code": SESSION_STARTED_ELSEWHERE_CODE,
                "detail": detail,
            },
            status=401,
        )
