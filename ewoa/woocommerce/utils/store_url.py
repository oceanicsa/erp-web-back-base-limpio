"""Normalización de ``store_url`` (ERP → WooCommerce) y errores de red legibles."""

from __future__ import annotations

import logging
import os
import re
from typing import Dict, Optional
from urllib.parse import urlparse, urlunparse

logger = logging.getLogger("ewoa.woocommerce.connection")

_LOCAL_DEV_HOST_RE = re.compile(
    r"^(localhost|127\.\d+\.\d+\.\d+|host\.docker\.internal"
    r"|.+\.local|.+\.test|.+\.localhost)$",
    re.IGNORECASE,
)


def _use_docker() -> bool:
    return os.environ.get("USE_DOCKER", "").lower() in ("yes", "true", "1")


def parse_store_host_aliases() -> Dict[str, str]:
    """
    ``WOOCOMMERCE_STORE_HOST_ALIASES=pao.local=host.docker.internal,woo.test=192.168.1.20``
    """
    raw = (os.environ.get("WOOCOMMERCE_STORE_HOST_ALIASES") or "").strip()
    if not raw:
        return {}
    aliases: Dict[str, str] = {}
    for part in raw.split(","):
        part = part.strip()
        if not part or "=" not in part:
            continue
        src, dst = part.split("=", 1)
        src = src.strip().lower()
        dst = dst.strip()
        if src and dst:
            aliases[src] = dst
    return aliases


def is_local_dev_store_host(host: str) -> bool:
    host = (host or "").strip().lower()
    if not host:
        return False
    return bool(_LOCAL_DEV_HOST_RE.match(host))


def resolve_query_string_auth(store_url: str) -> bool:
    """HTTP local → query string; HTTPS producción → OAuth en cabecera."""
    url = (store_url or "").strip()
    if not url:
        return False
    try:
        parsed = urlparse(url if "://" in url else f"http://{url}")
    except Exception:
        return False
    return (parsed.scheme or "http").lower() != "https"


def normalize_store_url(url: str) -> str:
    """
    Ajusta la URL para que el proceso del ERP (p. ej. Django en Docker) pueda
    alcanzar WooCommerce en el host o en la red local.

    - Producción (``https://mitienda.com``): sin cambios.
    - ``localhost`` / ``127.0.0.1`` con ``USE_DOCKER``: ``host.docker.internal``.
    - Dominios de desarrollo (``.local``, ``.test``, …): mismo mapeo en Docker.
    - Alias explícitos vía ``WOOCOMMERCE_STORE_HOST_ALIASES``.
    """
    url = (url or "").strip().rstrip("/")
    if not url:
        return url

    try:
        parsed = urlparse(url if "://" in url else f"http://{url}")
    except Exception:
        return url

    host = (parsed.hostname or "").lower()
    if not host:
        return url

    new_host: Optional[str] = None
    aliases = parse_store_host_aliases()
    if host in aliases:
        new_host = aliases[host].lower()
    elif (
        _use_docker()
        and is_local_dev_store_host(host)
        and host != "host.docker.internal"
    ):
        new_host = "host.docker.internal"

    if not new_host or new_host == host:
        return url

    port = parsed.port
    netloc = f"{new_host}:{port}" if port else new_host
    normalized = urlunparse(parsed._replace(netloc=netloc)).rstrip("/")
    logger.info(
        "[WC_CONN] store_url normalizada para cliente ERP: %r -> %r",
        url,
        normalized,
    )
    return normalized


def humanize_store_connection_error(exc: Exception) -> str:
    msg = str(exc)
    lower = msg.lower()
    if (
        "failed to resolve" in lower
        or "name resolution" in lower
        or "nameor service not known" in lower
    ):
        host_hint = ""
        match = re.search(r"host='([^']+)'", msg) or re.search(
            r"resolve '([^']+)'", msg
        )
        if match:
            host_hint = match.group(1)
        base = (
            "El servidor del ERP no puede resolver la URL de la tienda"
            + (f" ({host_hint})" if host_hint else "")
            + ". "
        )
        if _use_docker():
            return (
                base
                + "Si WooCommerce está en su PC, use http://host.docker.internal:PUERTO "
                "o defina WOOCOMMERCE_STORE_HOST_ALIASES (ej. pao.local=host.docker.internal). "
                "Si está en internet, use la URL pública https:// de la tienda."
            )
        return (
            base
            + "Compruebe DNS, hosts o use la IP/URL pública alcanzable desde este servidor."
        )
    if "connection refused" in lower:
        return (
            "No hay servicio WooCommerce en esa URL y puerto desde el servidor del ERP. "
            "Verifique que la tienda esté en ejecución y el puerto en la URL."
        )
    if "timed out" in lower or "timeout" in lower:
        return "Tiempo de espera agotado al conectar con la tienda. Revise red, firewall o URL."
    return msg
