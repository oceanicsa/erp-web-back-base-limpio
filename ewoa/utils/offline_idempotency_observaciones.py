"""Texto de observaciones para impresión/PDF (sin marcadores técnicos offline)."""

import re

OFFLINE_IDEMPOTENCY_MARKER_RE = re.compile(
    r"\[(?:INV|POS)_OFFLINE_(?:ORDER|ITEM):[^\]]+\]",
    re.IGNORECASE,
)

MENSAJE_DOCUMENTO_OFFLINE = "Documento generado de manera offline"


def observaciones_para_impresion(text: str | None) -> str:
    """
    Sustituye marcadores de idempotencia offline por mensaje legible.
    El resto del texto del usuario se conserva.
    """
    if text is None:
        return ""
    raw = str(text).strip()
    if not raw or not OFFLINE_IDEMPOTENCY_MARKER_RE.search(raw):
        return raw

    resultado = OFFLINE_IDEMPOTENCY_MARKER_RE.sub(MENSAJE_DOCUMENTO_OFFLINE, raw)
    # Evita repetir el mensaje si había varios marcadores
    resultado = re.sub(
        rf"(?:{re.escape(MENSAJE_DOCUMENTO_OFFLINE)}\s*)+",
        f"{MENSAJE_DOCUMENTO_OFFLINE} ",
        resultado,
    )
    resultado = re.sub(r"[ \t]{2,}", " ", resultado)
    resultado = re.sub(r"\n{3,}", "\n\n", resultado)
    return resultado.strip()
