"""
Cliente HTTP para la API de PrintNode (trabajos de impresión raw).
"""

from __future__ import annotations

import base64
import logging
from typing import Any

import requests
from django.conf import settings
from django.utils.translation import gettext as _

from ewoa.core.models.configuracion_general import ConfiguracionGeneral

logger = logging.getLogger(__name__)

PRINTJOBS_URL = "https://api.printnode.com/printjobs"
PRINTERS_URL = "https://api.printnode.com/printers"

PRINTNODE_API_KEY_CONFIG = "printnode_api_key"


def resolve_printnode_api_key() -> str:
    """
    API Key efectiva: primero ``PRINTNODE_API_KEY`` del .env / settings;
    si no hay, legacy en configuración general (``printnode_api_key``).
    """
    env_key = (getattr(settings, "PRINTNODE_API_KEY", None) or "").strip()
    if env_key:
        return env_key
    return ConfiguracionGeneral.get_text(PRINTNODE_API_KEY_CONFIG, default="").strip()


def _resolve_printnode_api_key() -> str:
    """Alias interno (compat)."""
    return resolve_printnode_api_key()


def list_printnode_printers() -> list[dict[str, Any]]:
    """GET /printers de PrintNode. Raises ValueError / RuntimeError."""
    api_key = resolve_printnode_api_key()
    if not api_key:
        raise ValueError(
            "No hay API Key de PrintNode. Configure PRINTNODE_API_KEY en el .env del servidor."
        )
    try:
        response = requests.get(
            PRINTERS_URL,
            auth=(api_key, ""),
            headers={"Accept": "application/json"},
            timeout=60,
        )
    except requests.RequestException as exc:
        logger.exception("Fallo de red al listar impresoras PrintNode")
        raise RuntimeError(f"No se pudo contactar a PrintNode: {exc}") from exc

    if not response.ok:
        body_preview = (response.text or "")[:500]
        raise RuntimeError(
            f"PrintNode respondió {response.status_code}: {body_preview or response.reason}"
        )

    data = response.json()
    if not isinstance(data, list):
        raise RuntimeError(
            _("Respuesta inesperada de PrintNode al listar impresoras.")
        )
    return data


def send_printnode_ticket(
    printer_id: int,
    ticket_bytes: bytes,
    *,
    title: str = "POS Ticket",
) -> Any:
    """
    Envía un ticket ESC/POS a PrintNode como trabajo raw en Base64.

    Autenticación: Basic Auth con la API Key como usuario y contraseña vacía.
    """
    api_key = resolve_printnode_api_key()
    if not api_key:
        raise ValueError(
            "No hay API Key de PrintNode. Configure PRINTNODE_API_KEY en el .env del servidor."
        )

    base64_ticket = base64.b64encode(ticket_bytes).decode("ascii")
    payload = {
        "printerId": printer_id,
        "title": title,
        "contentType": "raw_base64",
        "content": base64_ticket,
    }

    try:
        response = requests.post(
            PRINTJOBS_URL,
            json=payload,
            auth=(api_key, ""),
            headers={"Accept": "application/json"},
            timeout=60,
        )
    except requests.RequestException as exc:
        logger.exception("Fallo de red al llamar a PrintNode")
        raise RuntimeError(f"No se pudo contactar a PrintNode: {exc}") from exc

    if not response.ok:
        body_preview = (response.text or "")[:500]
        logger.warning(
            "PrintNode rechazó el trabajo: status=%s body=%s",
            response.status_code,
            body_preview,
        )
        raise RuntimeError(
            f"PrintNode respondió {response.status_code}: {body_preview or response.reason}"
        )

    try:
        return response.json()
    except ValueError:
        return response.text
