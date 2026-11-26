"""
Middleware para enlazar el tenant en peticiones públicas QR antes del router ORM.
"""

from __future__ import annotations

import re

from django.utils.deprecation import MiddlewareMixin

from ewoa.pos_qr.errors.errores_qr_table_token import QrTableTokenError
from ewoa.pos_qr.services.qr_token_resolver import QrTokenResolver

# Rutas públicas que incluyen token en la URL o cuerpo (bootstrap usa POST + sig)
QR_PUBLIC_TOKEN_PATTERNS = (
    re.compile(r"^/api/qr/(?P<token>[A-Za-z0-9_-]+)/validate/?$"),
    re.compile(r"^/api/public/qr/session/(?P<token>[A-Za-z0-9_-]+)/?$"),
    re.compile(r"^/api/public/qr/menu/(?P<token>[A-Za-z0-9_-]+)/?$"),
)
QR_PUBLIC_ORDER_PATH = re.compile(r"^/api/public/qr/order/?$")


class QrPublicTenantMiddleware(MiddlewareMixin):
    """
    Resuelve empresa/BD desde el token en rutas públicas QR.
    Debe ejecutarse después de AuthenticationMiddleware y antes de DynamicDatabaseMiddleware.
    """

    def process_request(self, request):
        path = request.path or ""
        token = None
        for pattern in QR_PUBLIC_TOKEN_PATTERNS:
            match = pattern.match(path)
            if match:
                token = match.group("token")
                break

        if not token and QR_PUBLIC_ORDER_PATH.match(path):
            try:
                import json

                body = getattr(request, "body", b"") or b""
                if body:
                    payload = json.loads(body.decode("utf-8"))
                    token = (payload.get("token") or "").strip()
            except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
                token = None

        if not token:
            return None

        try:
            ctx = QrTokenResolver.resolve(token, bind_tenant=True, public=True)
        except QrTableTokenError:
            return None

        request.qr_public_token = token
        request.qr_public_empresa_id = ctx.empresa_id
        request.qr_public_mesa_id = ctx.mesa_id
        request.qr_session_context = ctx
        return None
