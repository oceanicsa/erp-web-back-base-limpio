"""
Scrap CUNE real en catálogo DIAN (paridad IPC FaclatamConsultarDocumento).
"""

from __future__ import annotations

import logging
import re
from typing import Optional

import requests

logger = logging.getLogger(__name__)

_URL_PROD = "https://catalogo-vpfe.dian.gov.co/document/ShowDocumentToPublic/"
_URL_HAB = "https://catalogo-vpfe-hab.dian.gov.co/document/ShowDocumentToPublic/"
_CUNE_RE = re.compile(
    r'class="cufe-text"[\s\S]*?([a-fA-F0-9]{80,})',
    re.IGNORECASE,
)


def _extraer_cune_html(html: str) -> Optional[str]:
    match = _CUNE_RE.search(html or "")
    if not match:
        return None
    return match.group(1).strip()


def _fetch_cune(url_base: str, cune_for_request: str) -> Optional[str]:
    url = url_base + (cune_for_request or "").strip()
    if len(url) < len(url_base) + 10:
        return None
    try:
        response = requests.get(url, timeout=30)
        response.raise_for_status()
    except requests.RequestException as exc:
        logger.warning("scrap CUNE DIAN falló url=%s: %s", url[:80], exc)
        return None
    return _extraer_cune_html(response.text)


def scrap_cune_catalogo_dian(cune_for_request: str) -> Optional[str]:
    """
    Intenta prod y habilitación (IPC usa ambiente del operador).
    """
    token = (cune_for_request or "").strip()
    if not token:
        return None
    for base in (_URL_PROD, _URL_HAB):
        found = _fetch_cune(base, token)
        if found:
            return found
    return None
