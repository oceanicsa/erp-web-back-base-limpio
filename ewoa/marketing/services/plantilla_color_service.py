"""Utilidades para derivar colores de tema desde el color primario de plantilla."""

from __future__ import annotations

import re

COLOR_PRIMARIO_DEFECTO = "#FF6F28"
HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def normalizar_color_hex(valor: str | None) -> str:
    color = (valor or COLOR_PRIMARIO_DEFECTO).strip().upper()
    if not HEX_COLOR_RE.fullmatch(color):
        return COLOR_PRIMARIO_DEFECTO
    return color


def _hex_a_rgb(hex_color: str) -> tuple[int, int, int]:
    valor = hex_color.lstrip("#")
    return (
        int(valor[0:2], 16),
        int(valor[2:4], 16),
        int(valor[4:6], 16),
    )


def _rgb_a_hex(r: int, g: int, b: int) -> str:
    return (
        f"#{max(0, min(255, r)):02X}{max(0, min(255, g)):02X}{max(0, min(255, b)):02X}"
    )


def _mezclar_con_blanco(hex_color: str, ratio: float) -> str:
    r, g, b = _hex_a_rgb(hex_color)
    return _rgb_a_hex(
        int(r + (255 - r) * ratio),
        int(g + (255 - g) * ratio),
        int(b + (255 - b) * ratio),
    )


def _aclarar_color(hex_color: str, factor: float) -> str:
    return _mezclar_con_blanco(hex_color, factor)


def _oscurecer_color(hex_color: str, factor: float) -> str:
    r, g, b = _hex_a_rgb(hex_color)
    return _rgb_a_hex(
        int(r * (1 - factor)),
        int(g * (1 - factor)),
        int(b * (1 - factor)),
    )


def tema_desde_color_primario(color_primario: str | None) -> dict[str, str]:
    primario = normalizar_color_hex(color_primario)
    return {
        "color_primario": primario,
        "color_primario_claro": _aclarar_color(primario, 0.35),
        "color_primario_suave": _mezclar_con_blanco(primario, 0.92),
        "color_primario_borde": _mezclar_con_blanco(primario, 0.72),
        "color_primario_oscuro": _oscurecer_color(primario, 0.28),
    }
