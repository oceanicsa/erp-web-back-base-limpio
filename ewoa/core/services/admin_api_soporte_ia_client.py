"""
Cliente admin API — agente de soporte IA (internal).
"""

from __future__ import annotations

import logging

import requests
from django.conf import settings

from ewoa.core.services.admin_api_client import (
    DEFAULT_TIMEOUT,
    _admin_api_url,
    _base_url,
    _get_headers,
)

logger = logging.getLogger(__name__)


def get_soporte_ia_config(timeout: int = DEFAULT_TIMEOUT) -> dict | None:
    if (
        not _base_url()
        or not (getattr(settings, "ADMIN_SERVICE_TOKEN", "") or "").strip()
    ):
        return None
    url = _admin_api_url("internal/soporte-ia/config/")
    try:
        response = requests.get(url, headers=_get_headers(), timeout=timeout)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, dict) else None
    except requests.RequestException as exc:
        logger.warning("[Admin API] soporte-ia config: %s", exc)
        return None


def get_empresa_soporte_ia_cupo(
    empresa_id: int,
    timeout: int = DEFAULT_TIMEOUT,
) -> dict | None:
    if (
        not _base_url()
        or not (getattr(settings, "ADMIN_SERVICE_TOKEN", "") or "").strip()
    ):
        return None
    url = _admin_api_url(f"internal/empresas/{empresa_id}/soporte-ia-cupo/")
    try:
        response = requests.get(url, headers=_get_headers(), timeout=timeout)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, dict) else None
    except requests.RequestException as exc:
        logger.warning(
            "[Admin API] soporte-ia-cupo empresa %s: %s",
            empresa_id,
            exc,
        )
        return None


def reservar_soporte_ia_cupo(
    empresa_id: int,
    timeout: int = DEFAULT_TIMEOUT,
) -> dict | None:
    return _post_cupo(empresa_id, {"accion": "reservar"}, timeout=timeout)


def revertir_soporte_ia_cupo(
    empresa_id: int,
    timeout: int = DEFAULT_TIMEOUT,
) -> dict | None:
    return _post_cupo(empresa_id, {"accion": "revertir"}, timeout=timeout)


def registrar_soporte_ia_pregunta(  # pylint: disable=too-many-arguments
    empresa_id: int,
    *,
    iteraciones: int = 1,
    tokens_entrada: int = 0,
    tokens_salida: int = 0,
    costo_estimado_usd: float = 0,
    auditoria: dict | None = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> dict | None:
    body = {
        "accion": "registrar",
        "iteraciones": iteraciones,
        "tokens_entrada": tokens_entrada,
        "tokens_salida": tokens_salida,
        "costo_estimado_usd": costo_estimado_usd,
    }
    if auditoria:
        body["auditoria"] = auditoria
    return _post_cupo(empresa_id, body, timeout=timeout)


def _post_cupo(
    empresa_id: int,
    body: dict,
    *,
    timeout: int,
) -> dict | None:
    if (
        not _base_url()
        or not (getattr(settings, "ADMIN_SERVICE_TOKEN", "") or "").strip()
    ):
        return None
    url = _admin_api_url(f"internal/empresas/{empresa_id}/soporte-ia-cupo/")
    try:
        response = requests.post(
            url,
            headers=_get_headers(),
            json=body,
            timeout=timeout,
        )
        if response.status_code == 404:
            return None
        if response.status_code == 403:
            data = response.json()
            return data if isinstance(data, dict) else {"agotado": True}
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, dict) else None
    except requests.RequestException as exc:
        logger.warning(
            "[Admin API] soporte-ia POST empresa %s: %s",
            empresa_id,
            exc,
        )
        return None
