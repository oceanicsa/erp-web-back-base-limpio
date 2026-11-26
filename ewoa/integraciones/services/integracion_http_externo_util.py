"""HTTP saliente hacia APIs de terceros (pull / envío).

Solo HTTPS y anti-SSRF.
"""

from __future__ import annotations

import ipaddress
import json
import socket
from typing import Any
from urllib.parse import urljoin, urlparse

import requests

from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError

_MAX_RESPONSE_BYTES = 10 * 1024 * 1024


def _ip_publica_resoluble(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if ip.is_private or ip.is_loopback or ip.is_link_local:
        return False
    if ip.is_unspecified or ip.is_reserved or ip.is_multicast:
        return False
    return True


def url_externa_permitida(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme != "https":
        return False
    host = parsed.hostname or ""
    if not host:
        return False
    if host in ("localhost", "127.0.0.1", "169.254.169.254"):
        return False
    try:
        for info in socket.getaddrinfo(host, None):
            ip = ipaddress.ip_address(info[4][0])
            if not _ip_publica_resoluble(ip):
                return False
    except socket.gaierror:
        return False
    return True


def construir_url(base: str, endpoint: str = "") -> str:
    base = (base or "").strip().rstrip("/")
    ep = (endpoint or "").strip()
    if not base:
        raise IntegracionNegocioError("Falta url_base del destino")
    if ep:
        return urljoin(f"{base}/", ep.lstrip("/"))
    return base


def extraer_valor_ruta(data: Any, ruta: str) -> Any:
    """Ruta con puntos, ej.

    data.items.
    """
    if not ruta or not str(ruta).strip():
        return data
    actual = data
    for parte in str(ruta).strip().split("."):
        if parte == "":
            continue
        if not isinstance(actual, dict):
            return None
        actual = actual.get(parte)
    return actual


def normalizar_headers_extra(raw: Any) -> dict[str, str]:
    """
    Lista [{nombre, valor}] o dict → cabeceras HTTP (sin secretos en logs).
    """
    out: dict[str, str] = {}
    if raw in (None, "", [], {}):
        return out
    if isinstance(raw, dict):
        for key, val in raw.items():
            if key and val not in (None, ""):
                out[str(key).strip()] = str(val)
        return out
    if isinstance(raw, list):
        for row in raw:
            if not isinstance(row, dict):
                continue
            nombre = (row.get("nombre") or row.get("name") or "").strip()
            valor = row.get("valor") if "valor" in row else row.get("value")
            if nombre and valor not in (None, ""):
                out[nombre] = str(valor)
        return out
    raise IntegracionNegocioError(
        "headers_extra debe ser lista de objetos o un mapa",
        code="INTEGRACION_CONEXION",
    )


def cabeceras_destino_completas(
    destino: Any,
    credenciales: dict[str, Any],
    *,
    extras: dict[str, str] | None = None,
) -> dict[str, str]:
    headers = cabeceras_auth(destino.tipo_auth, credenciales)
    raw_extra = getattr(destino, "headers_extra", None)
    headers.update(normalizar_headers_extra(raw_extra))
    if extras:
        headers.update(extras)
    return headers


def cabeceras_auth(
    tipo_auth: str,
    credenciales: dict[str, Any],
) -> dict[str, str]:
    tipo = (tipo_auth or "none").strip().lower()
    if tipo in ("", "none", "sin_auth"):
        return {}
    if tipo == "api_key":
        header = str(credenciales.get("header") or "X-Api-Key")
        valor = credenciales.get("api_key") or credenciales.get("key")
        if not valor:
            raise IntegracionNegocioError("Falta api_key en credenciales del destino")
        return {header: str(valor)}
    if tipo == "bearer":
        token = credenciales.get("token") or credenciales.get("access_token")
        if not token:
            raise IntegracionNegocioError("Falta token bearer en credenciales")
        return {"Authorization": f"Bearer {token}"}
    if tipo == "basic":
        user = credenciales.get("username") or credenciales.get("user")
        if not user:
            raise IntegracionNegocioError("Falta usuario en auth basic")
        return {}  # requests auth tuple se aplica aparte
    raise IntegracionNegocioError(f"tipo_auth no soportado: {tipo_auth}")


def auth_requests_tuple(
    tipo_auth: str,
    credenciales: dict[str, Any],
) -> tuple[str, str] | None:
    tipo = (tipo_auth or "").strip().lower()
    if tipo != "basic":
        return None
    user = str(credenciales.get("username") or credenciales.get("user") or "")
    password = str(credenciales.get("password") or "")
    return (user, password)


def http_request_json(  # pylint: disable=too-many-arguments
    *,
    method: str,
    url: str,
    headers: dict[str, str] | None = None,
    auth: tuple[str, str] | None = None,
    json_body: Any = None,
    timeout: int = 60,
) -> tuple[int, Any]:
    if not url_externa_permitida(url):
        raise IntegracionNegocioError(
            "URL de destino no permitida (solo HTTPS público)",
            code="INTEGRACION_DESTINO_URL",
        )
    metodo = (method or "GET").upper()
    kwargs: dict[str, Any] = {
        "headers": headers or {},
        "timeout": timeout,
        "allow_redirects": False,
    }
    if auth:
        kwargs["auth"] = auth
    if json_body is not None and metodo in ("POST", "PUT", "PATCH"):
        kwargs["json"] = json_body
    try:
        resp = requests.request(metodo, url, **kwargs)
    except requests.RequestException as exc:
        raise IntegracionNegocioError(
            f"Destino no disponible: {exc}",
            code="INTEGRACION_DESTINO_NO_DISPONIBLE",
        ) from exc
    raw = resp.content or b""
    if len(raw) > _MAX_RESPONSE_BYTES:
        raise IntegracionNegocioError(
            "Respuesta del destino excede el tamaño permitido",
            code="INTEGRACION_DESTINO_RESPUESTA",
        )
    try:
        cuerpo = json.loads(raw.decode("utf-8")) if raw else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        cuerpo = raw[:2000].decode("utf-8", errors="replace")
    return resp.status_code, cuerpo
