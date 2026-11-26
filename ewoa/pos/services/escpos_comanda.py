"""Construcción mínima de tickets ESC/POS para comandas de cocina/barra.

Importante: este módulo NO debe enviar pulso de cajón monedero (ESC p).
El monedero solo se abre vía ``escpos_cash_drawer.build_escpos_cash_drawer_kick_bytes``.
Al final del ticket se envía corte de papel (GS V), igual que la precuenta POS.
"""

from __future__ import annotations

import unicodedata
from decimal import Decimal

BOTTOM_FEED_LINES = 10
HEADER_GAP_LINES = 2
ITEM_GAP_LINES = 1
# Interlineado ampliado (por defecto ~30 dots en Epson).
LINE_SPACING_DOTS = 48

# Pulso estándar de cajón monedero — no debe aparecer en comandas.
_CASH_DRAWER_KICK_PREFIX = bytes([0x1B, 0x70])


def _sanitize_escpos_text(text: str) -> str:
    """Normaliza texto para impresoras ESC/POS que no manejan bien UTF-8 con tildes.

    Por simplicidad, se remueven acentos (Té -> Te) para evitar caracteres raros.
    """
    normalized = unicodedata.normalize("NFD", text)
    stripped = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
    return stripped


def _escpos_text_line(text: str) -> bytes:
    safe = _sanitize_escpos_text(text)
    return safe.encode("ascii", errors="replace") + b"\n"


def _feed(lines: int = 1) -> bytes:
    return b"\n" * max(0, lines)


def _fmt_cantidad(cantidad: Decimal) -> str:
    s = format(cantidad, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s or "0"


def build_escpos_comanda_bytes(  # pylint: disable=too-many-arguments,too-many-locals
    *,
    titulo: str,
    mesa: str,
    documento_ref: str,
    impreso_en: str,
    lineas: list[dict],
    seccion_restaurante: str | None = None,
) -> bytes:
    """Arma bytes ESC/POS con encabezado, mesa, documento y líneas de ítems.

    ``lineas`` espera dicts con claves: cantidad (Decimal|str|int|float), nombre (str),
    observacion (str, opcional).
    """
    esc = b"\x1b"
    gs = b"\x1d"
    buf = bytearray()
    buf.extend(esc + b"@")
    # Título centrado y en tamaño doble (ancho x alto)
    buf.extend(esc + b"a\x01")
    buf.extend(gs + b"!\x11")
    buf.extend(_escpos_text_line(titulo))
    buf.extend(gs + b"!\x00")
    buf.extend(esc + b"a\x00")
    buf.extend(_feed(HEADER_GAP_LINES))
    buf.extend(esc + b"3" + bytes([LINE_SPACING_DOTS]))
    # Mesa destacada (doble altura + negrita)
    buf.extend(gs + b"!\x10")
    buf.extend(esc + b"E\x01")
    buf.extend(_escpos_text_line(f"Mesa: {mesa}"))
    buf.extend(esc + b"E\x00")
    buf.extend(gs + b"!\x00")
    seccion_txt = (seccion_restaurante or "").strip()
    if seccion_txt:
        buf.extend(_escpos_text_line(f"Seccion: {seccion_txt}"))
    buf.extend(_escpos_text_line(documento_ref))
    buf.extend(_escpos_text_line(f"Impreso: {impreso_en}"))
    buf.extend(_feed(1))
    buf.extend(_escpos_text_line("-" * 32))
    buf.extend(_feed(HEADER_GAP_LINES))

    for raw in lineas:
        cant = raw.get("cantidad")
        if isinstance(cant, Decimal):
            cant_s = _fmt_cantidad(cant)
        else:
            cant_s = _fmt_cantidad(Decimal(str(cant)))
        nombre = str(raw.get("nombre") or "").strip() or "—"
        obs = str(raw.get("observacion") or "").strip()
        buf.extend(gs + b"!\x10")
        buf.extend(esc + b"E\x01")
        buf.extend(_escpos_text_line(f"{cant_s} x {nombre}"))
        buf.extend(esc + b"E\x00")
        buf.extend(gs + b"!\x00")
        if obs:
            buf.extend(_escpos_text_line(f"   Obs: {obs}"))
        buf.extend(_feed(ITEM_GAP_LINES))

    buf.extend(esc + b"2")
    buf.extend(_feed(BOTTOM_FEED_LINES))
    buf.extend(gs + b"V\x00")
    ticket = bytes(buf)
    assert _CASH_DRAWER_KICK_PREFIX not in ticket
    return ticket
