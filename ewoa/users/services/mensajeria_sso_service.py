"""Integración SSO Oceanic: Mensajería (Comercial) y OSD (Mesa de Ayuda)."""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlencode, urlparse

import requests
from django.conf import settings

logger = logging.getLogger(__name__)


class MensajeriaSsoError(Exception):
    """Error al iniciar sesión SSO con servicios Oceanic."""


def _sso_secret() -> str:
    return (getattr(settings, "MENSAJERIA_SSO_SECRET", None) or "").strip() or (
        getattr(settings, "OCEANIC_SSO_SECRET", None) or ""
    ).strip()


def _log_respuesta_sso(
    *,
    service_label: str,
    sso_url: str,
    payload: dict[str, str],
    response: requests.Response,
) -> None:
    body = response.text
    if not body and response.content:
        body = response.content.decode("utf-8", errors="replace")
    logger.info(
        "SSO %s >>> POST %s | payload=%s",
        service_label,
        sso_url,
        payload,
    )
    logger.info(
        "SSO %s <<< status=%s %s | headers=%s | body=%s",
        service_label,
        response.status_code,
        response.reason or "",
        dict(response.headers),
        body if body is not None else "",
    )


def _extraer_mensaje_error(response: requests.Response) -> str | None:
    try:
        data = response.json()
    except ValueError:
        return None
    if isinstance(data, dict):
        for key in ("error", "detail", "message"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None


def _login_path_from_code(sso_endpoint: str) -> str:
    path = urlparse(sso_endpoint).path or ""
    if "/api/sso/login" in path:
        return "/cuenta/sso/entrar/"
    if "/api/sso" in path:
        return "/auth/sso"
    return path or "/auth/sso"


def _extraer_url_acceso(response: requests.Response, sso_endpoint: str) -> str | None:
    if response.status_code in (301, 302, 303, 307, 308):
        location = (response.headers.get("Location") or "").strip()
        if location:
            return location

    if response.status_code >= 400:
        return None

    text = (response.text or "").strip()
    if text.startswith("http://") or text.startswith("https://"):
        return text

    data: Any = None
    if text:
        try:
            data = response.json()
        except ValueError:
            data = None
    elif response.content:
        try:
            data = response.json()
        except ValueError:
            data = None

    if isinstance(data, str) and data.startswith("http"):
        return data.strip()

    if isinstance(data, dict):
        for key in ("redirect_url", "url", "login_url", "redirect", "sso_url"):
            value = data.get(key)
            if isinstance(value, str) and value.strip().startswith("http"):
                return value.strip()

        code = data.get("code")
        if code is not None and str(code).strip():
            parsed = urlparse(sso_endpoint)
            origin = f"{parsed.scheme}://{parsed.netloc}"
            login_path = _login_path_from_code(sso_endpoint)
            return f"{origin}{login_path}?{urlencode({'code': str(code).strip()})}"

    return None


def _iniciar_sso(
    *,
    sso_url: str,
    service_label: str,
    email: str,
    nombre: str,
    empresa_nombre: str,
    nit: str,
    extra_payload: dict[str, str] | None = None,
) -> str:
    secret = _sso_secret()
    if not secret:
        raise MensajeriaSsoError(
            "Integración SSO no configurada (MENSAJERIA_SSO_SECRET)."
        )

    payload = {
        "email": (email or "").strip(),
        "nombre": (nombre or "").strip(),
        "empresa_nombre": (empresa_nombre or "").strip(),
        "nit": (nit or "").strip(),
    }
    if extra_payload:
        for key, value in extra_payload.items():
            if value is not None and str(value).strip():
                payload[key] = str(value).strip()
    if not payload["email"]:
        raise MensajeriaSsoError("El usuario no tiene correo electrónico.")
    if not payload["nit"]:
        raise MensajeriaSsoError("La empresa no tiene NIT configurado.")

    endpoint = (sso_url or "").strip()

    try:
        response = requests.post(
            endpoint,
            json=payload,
            headers={
                "Content-Type": "application/json",
                "X-SSO-Secret": secret,
            },
            timeout=30,
            allow_redirects=False,
        )
    except requests.RequestException as exc:
        logger.exception("Error de red al llamar SSO %s", service_label)
        raise MensajeriaSsoError(
            f"No se pudo contactar el servicio de {service_label}."
        ) from exc

    _log_respuesta_sso(
        service_label=service_label,
        sso_url=endpoint,
        payload=payload,
        response=response,
    )

    if response.status_code >= 400:
        error_msg = _extraer_mensaje_error(response)
        if error_msg:
            raise MensajeriaSsoError(error_msg)
        raise MensajeriaSsoError(
            f"El servicio de {service_label} rechazó la solicitud SSO "
            f"(HTTP {response.status_code})."
        )

    redirect_url = _extraer_url_acceso(response, endpoint)
    if not redirect_url:
        logger.warning(
            "SSO %s: no se pudo extraer URL de acceso (ver logs INFO anteriores).",
            service_label,
        )
        raise MensajeriaSsoError(
            f"El servicio de {service_label} no devolvió una URL de acceso válida."
        )
    return redirect_url


def iniciar_sso_mensajeria(
    *,
    email: str,
    nombre: str,
    empresa_nombre: str,
    nit: str,
) -> str:
    """POST a mensajeria.oceanicsa.com/api/sso → redirect_url con ?code=..."""
    sso_url = (
        getattr(settings, "MENSAJERIA_SSO_URL", None)
        or "https://mensajeria.oceanicsa.com/api/sso"
    )
    return _iniciar_sso(
        sso_url=sso_url,
        service_label="mensajería",
        email=email,
        nombre=nombre,
        empresa_nombre=empresa_nombre,
        nit=nit,
    )


def iniciar_sso_osd(
    *,
    email: str,
    nombre: str,
    empresa_nombre: str,
    nit: str,
    cuenta_url: str | None = None,
) -> str:
    """POST a osdpruebas.oceanicsa.com/api/sso/login/ → redirect_url con ?code=..."""
    sso_url = (
        getattr(settings, "OSD_SSO_URL", None)
        or "https://osdpruebas.oceanicsa.com/api/sso/login/"
    )
    cuenta = (cuenta_url or "").strip() or (
        getattr(settings, "OSD_SSO_CUENTA_URL", None) or "oceanicsa"
    ).strip()
    return _iniciar_sso(
        sso_url=sso_url,
        service_label="Mesa de Ayuda (OSD)",
        email=email,
        nombre=nombre,
        empresa_nombre=empresa_nombre,
        nit=nit,
        extra_payload={"cuenta_url": cuenta, "origen": "connecta"},
    )
