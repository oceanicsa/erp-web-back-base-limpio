"""Formato y lectura de documento_externo en importación de cartera CxC/CxP."""

from __future__ import annotations

import re
from typing import Optional

_IMPORTACION_RE = re.compile(
    r"^IMPORTACION-(CXC|CXP)\((.+)\)$",
    re.IGNORECASE,
)


def formato_documento_externo_importacion(modulo: str, numero_factura: str) -> str:
    """Ej: IMPORTACION-CXC(FV-1001)."""
    etiqueta = "CXC" if modulo == "cxc" else "CXP"
    return f"IMPORTACION-{etiqueta}({str(numero_factura or '').strip()})"


def extraer_referencia_importacion(documento_externo: Optional[str]) -> Optional[str]:
    """Devuelve el número entre paréntesis o None si no es importación."""
    texto = str(documento_externo or "").strip()
    if not texto:
        return None
    match = _IMPORTACION_RE.match(texto)
    if not match:
        return None
    return match.group(2).strip() or None
