"""
Middleware tenant rutas públicas tienda virtual.
"""

from __future__ import annotations

import re

from django.utils.deprecation import MiddlewareMixin

from ewoa.facturacion_qr.errors.errores_facturacion_qr import FacturacionQrError
from ewoa.facturacion_qr.services.facturacion_qr_token_resolver import (
    FacturacionQrTokenResolver,
)

FQR_PUBLIC_TOKEN_PATTERNS = (
    re.compile(r"^/api/public/facturacion-qr/session/(?P<token>[A-Za-z0-9_-]+)/?$"),
    re.compile(r"^/api/public/facturacion-qr/menu/(?P<token>[A-Za-z0-9_-]+)/?$"),
)
FQR_PUBLIC_BODY_TOKEN_PATHS = (
    re.compile(r"^/api/public/facturacion-qr/order/?$"),
    re.compile(r"^/api/public/facturacion-qr/checkout/(datos|opciones)/?$"),
    re.compile(r"^/api/public/facturacion-qr/pago/"),
)


class FacturacionQrPublicTenantMiddleware(MiddlewareMixin):
    def process_request(self, request):
        path = request.path or ""
        token = None
        for pattern in FQR_PUBLIC_TOKEN_PATTERNS:
            match = pattern.match(path)
            if match:
                token = match.group("token")
                break

        if not token:
            for pattern in FQR_PUBLIC_BODY_TOKEN_PATHS:
                if pattern.match(path):
                    try:
                        import json

                        body = getattr(request, "body", b"") or b""
                        if body:
                            payload = json.loads(body.decode("utf-8"))
                            token = (payload.get("token") or "").strip()
                    except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
                        token = None
                    break

        if not token:
            return None

        try:
            ctx = FacturacionQrTokenResolver.resolve(
                token, bind_tenant=True, public=True
            )
        except FacturacionQrError:
            return None

        request.fqr_public_token = token
        request.fqr_public_empresa_id = ctx.empresa_id
        request.fqr_session_context = ctx
        return None
