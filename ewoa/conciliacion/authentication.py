"""Autenticación JWT para APIs consumidas por el Portal de Conciliación."""

from __future__ import annotations

import logging
from typing import Any, Optional, Tuple

import jwt
from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from ewoa.core.middleware import set_current_user

logger = logging.getLogger(__name__)
User = get_user_model()

_ORIGEN_ESPERADO = "Erp-web"


def decodificar_token_conciliacion(token: str) -> dict[str, Any]:
    """Decodifica y valida un JWT HS256 emitido para conciliación."""
    secret = (getattr(settings, "CONCILIACION_JWT_SECRET", None) or "").strip()
    if not secret:
        raise AuthenticationFailed(
            "Integración Conciliación no configurada (CONCILIACION_JWT_SECRET)."
        )
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            options={"require": ["exp", "iat"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationFailed("Token expirado.") from exc
    except jwt.PyJWTError as exc:
        raise AuthenticationFailed("Token inválido.") from exc
    return payload


class ConciliacionJWTAuthentication(BaseAuthentication):
    """
    Autentica peticiones del portal vía ``Authorization: Bearer <JWT>``.

    El JWT debe incluir ``usuarioId`` y ``empresaId`` (emitido en el SSO).

    Igual que MCP: el portal no manda cookie de sesión, así que el middleware
    de BD no ve usuario autenticado. Tras validar el JWT hay que enlazar el
    tenant con ``set_current_user`` para que el router use la BD de la empresa.
    """

    keyword = "Bearer"

    def authenticate(self, request) -> Optional[Tuple[Any, dict[str, Any]]]:
        auth_header = request.headers.get("Authorization", "")
        parts = auth_header.split(None, 1)
        if len(parts) != 2 or parts[0].lower() != "bearer":
            return None

        token = parts[1].strip()
        if not token:
            raise AuthenticationFailed("Token vacío.")

        payload = decodificar_token_conciliacion(token)
        origen = payload.get("origen")
        if origen is not None and origen != _ORIGEN_ESPERADO:
            raise AuthenticationFailed("Token con origen no autorizado.")

        usuario_id = payload.get("usuarioId")
        empresa_id = payload.get("empresaId")

        if not usuario_id or not empresa_id:
            raise AuthenticationFailed("Token incompleto (usuarioId/empresaId).")

        try:
            user = User.objects.get(
                pk=int(usuario_id),
                empresa_id=int(empresa_id),
                is_active=True,
            )
        except (User.DoesNotExist, TypeError, ValueError) as exc:
            raise AuthenticationFailed(
                "Usuario o empresa del token no válidos."
            ) from exc

        # Portal → ERP sin sesión: enlazar BD empresa (mismo patrón que MCP).
        set_current_user(user)

        logger.debug(
            "Conciliación JWT OK usuario_id=%s empresa_id=%s path=%s",
            usuario_id,
            empresa_id,
            request.path,
        )
        return user, payload
