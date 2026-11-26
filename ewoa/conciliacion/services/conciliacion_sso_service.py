"""
Servicio SSO para el Portal de Conciliación Bancaria.

Contrato actual del Portal (Nefer):
  POST {PORTAL}/auth/iniciar-sesion
  Headers:
    Content-Type: application/json
    x-oc-origen: Erp-web
    x-oc-oceanic: <NIT>
    x-oc-empresa: <NIT>
  Body:
    {
      "nit": "...",
      "empresa": "...",
      "origen": "Erp-web",
      "token": "<JWT HS256 firmado por el ERP>",
      "apiBaseUrl": "https://api.…/api/",
      "empresaId": ...,
      "usuarioId": ...,
      "nombreUsuario": "...",
      "email": "..."
    }

El ERP firma el JWT con CONCILIACION_JWT_SECRET (mismo secreto que valida
Bearer en APIs Portal → ERP).

Configuración:
    CONCILIACION_SSO_PORTAL_URL
    CONCILIACION_JWT_SECRET
    CONCILIACION_JWT_EXPIRY_H
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any
from urllib.parse import urlencode, urlparse, urlunparse

import requests
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

from ewoa.conciliacion.errors.errores_conciliacion import ConciliacionSsoError

_SSO_PATH = "/auth/iniciar-sesion"
# Portal exige exactamente esta capitalización (no "erp-web").
_ORIGEN = "Erp-web"


def _jwt_secret() -> str:
    secret = (getattr(settings, "CONCILIACION_JWT_SECRET", None) or "").strip()
    if not secret:
        raise ConciliacionSsoError(
            "Integración Conciliación no configurada (CONCILIACION_JWT_SECRET)."
        )
    return secret


def _portal_base_url() -> str:
    url = (getattr(settings, "CONCILIACION_SSO_PORTAL_URL", None) or "").strip()
    if not url:
        raise ConciliacionSsoError(
            "Portal de Conciliación no configurado (CONCILIACION_SSO_PORTAL_URL)."
        )
    return url.rstrip("/")


def _expiry_hours() -> int:
    try:
        return int(getattr(settings, "CONCILIACION_JWT_EXPIRY_H", 72))
    except (TypeError, ValueError):
        return 72


def _normalizar_api_base(api_base_url: str | None) -> str | None:
    api_base = (api_base_url or "").strip().rstrip("/") or None
    if not api_base:
        return None
    if api_base.endswith("/api"):
        return api_base
    if "/api" not in api_base:
        return f"{api_base}/api"
    return api_base


def _datos_identidad(user: Any, empresa: Any, nit: str) -> dict[str, Any]:
    email = (
        getattr(user, "email_sin_prefijo", None) or getattr(user, "email", None) or ""
    ).strip()
    nombre = (getattr(user, "name", None) or "").strip() or (
        email.split("@")[0] if email else ""
    )
    empresa_id = getattr(empresa, "id", None) or getattr(user, "empresa_id", None)
    usuario_id = getattr(user, "id", None)
    return {
        "empresaId": empresa_id,
        "usuarioId": usuario_id,
        "nombreUsuario": nombre,
        "email": email,
        "nit": nit,
    }


def _generar_jwt(
    user: Any,
    empresa: Any,
    nit: str,
    *,
    api_base_url: str | None,
) -> str:
    """JWT HS256 que el Portal espera en body.token y puede reusar como Bearer."""
    try:
        import jwt
    except ImportError as exc:
        raise ConciliacionSsoError("Dependencia 'PyJWT' no está instalada.") from exc

    secret = _jwt_secret()
    ahora = timezone.now()
    expiracion = ahora + timedelta(hours=_expiry_hours())
    identidad = _datos_identidad(user, empresa, nit)

    payload: dict[str, Any] = {
        **identidad,
        "origen": _ORIGEN,
        "fechaExpiracion": expiracion.isoformat(),
        "iat": int(ahora.timestamp()),
        "exp": int(expiracion.timestamp()),
    }
    if api_base_url:
        payload["apiBaseUrl"] = api_base_url

    token: str = jwt.encode(payload, secret, algorithm="HS256")
    # PyJWT<2 puede devolver bytes
    if isinstance(token, bytes):
        token = token.decode("utf-8")

    logger.info(
        "Conciliación SSO: JWT generado usuario_id=%s empresa_id=%s nit=%s exp=%s",
        identidad.get("usuarioId"),
        identidad.get("empresaId"),
        nit,
        expiracion.isoformat(),
    )
    return token


def _extraer_json(response: requests.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return None


def _extraer_redirect_url(
    response: requests.Response,
    *,
    portal_base: str,
) -> str | None:
    if response.status_code in (301, 302, 303, 307, 308):
        location = (response.headers.get("Location") or "").strip()
        if location:
            return location

    if response.status_code >= 400:
        return None

    text = (response.text or "").strip()
    if text.startswith("http://") or text.startswith("https://"):
        return text

    data = _extraer_json(response)
    if isinstance(data, str) and data.startswith("http"):
        return data.strip()

    if isinstance(data, dict):
        for key in (
            "redirect_url",
            "url",
            "login_url",
            "redirect",
            "sso_url",
            "session_url",
        ):
            value = data.get(key)
            if isinstance(value, str) and value.strip().startswith("http"):
                return value.strip()

        # Algunos portales devuelven access_token específico para sesión del portal
        for key in ("access_token", "accessToken"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return _url_portal_con_token(portal_base, value.strip())

        code = data.get("code") or data.get("session") or data.get("sessionId")
        if code:
            parsed = urlparse(portal_base)
            return f"{parsed.scheme}://{parsed.netloc}/auth/sesion?code={str(code).strip()}"

    return None


def _url_portal_con_token(portal_base: str, access_token: str) -> str:
    parsed = urlparse(portal_base)
    query = urlencode({"token": access_token})
    return urlunparse((parsed.scheme, parsed.netloc, "/", "", query, ""))


def _extraer_error(response: requests.Response) -> str | None:
    data = _extraer_json(response)
    if isinstance(data, dict):
        for key in ("error", "detail", "message", "mensaje"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None


def iniciar_sso_conciliacion(
    user: Any,
    empresa: Any,
    *,
    api_base_url: str | None = None,
) -> str:
    """
    Genera JWT, lo envía al Portal (body.token + apiBaseUrl) y retorna URL al front.
    """
    base = _portal_base_url()
    sso_url = f"{base}{_SSO_PATH}"

    nit = (
        getattr(empresa, "nit", None)
        or getattr(empresa, "numero_identificacion", None)
        or ""
    )
    nit = str(nit).strip()
    if not nit:
        raise ConciliacionSsoError(
            "La empresa no tiene NIT configurado.",
            status_code=400,
        )

    empresa_nombre = (
        getattr(empresa, "razon_social", None) or getattr(empresa, "nombre", None) or ""
    ).strip()

    api_base_config = (getattr(settings, "API_PUBLIC_URL", None) or "").strip().rstrip(
        "/"
    ) or None
    api_base = _normalizar_api_base(api_base_config or api_base_url)
    api_base_final = None
    if api_base:
        api_base_final = f"{api_base}/" if not api_base.endswith("/") else api_base

    identidad = _datos_identidad(user, empresa, nit)
    token = _generar_jwt(user, empresa, nit, api_base_url=api_base_final)

    payload: dict[str, Any] = {
        "nit": nit,
        "empresa": empresa_nombre,
        "origen": _ORIGEN,
        "token": token,
        **identidad,
    }
    if api_base_final:
        payload["apiBaseUrl"] = api_base_final

    headers = {
        "Content-Type": "application/json",
        "x-oc-origen": _ORIGEN,
        "x-oc-oceanic": nit,
        "x-oc-empresa": nit,
    }

    # Log completo de lo que enviamos al Portal (para depurar con Nefer).
    try:
        import jwt as pyjwt

        claims_para_log = pyjwt.decode(
            token,
            _jwt_secret(),
            algorithms=["HS256"],
        )
    except Exception:
        claims_para_log = {}

    logger.info(
        "Conciliación SSO >>> POST %s | headers=%s | body_sin_token=%s | "
        "jwt_claims=%s | token=%s",
        sso_url,
        headers,
        {k: v for k, v in payload.items() if k != "token"},
        claims_para_log,
        token,
    )

    try:
        response = requests.post(
            sso_url,
            json=payload,
            headers=headers,
            timeout=30,
            allow_redirects=False,
        )
    except requests.RequestException as exc:
        logger.exception("Error de red al llamar portal de conciliación")
        raise ConciliacionSsoError(
            "No se pudo contactar el Portal de Conciliación."
        ) from exc

    logger.info(
        "Conciliación SSO <<< status=%s | body=%s",
        response.status_code,
        (response.text or "")[:500],
    )

    if response.status_code >= 400:
        error_msg = _extraer_error(response)
        if error_msg:
            raise ConciliacionSsoError(error_msg)
        raise ConciliacionSsoError(
            f"El Portal de Conciliación rechazó la solicitud "
            f"(HTTP {response.status_code})."
        )

    redirect_url = _extraer_redirect_url(response, portal_base=base)
    if not redirect_url:
        raise ConciliacionSsoError(
            "El Portal no devolvió una URL de acceso tras iniciar-sesion."
        )

    logger.info("Conciliación SSO OK redirect=%s", redirect_url[:120])
    return redirect_url
