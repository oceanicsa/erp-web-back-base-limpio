"""
Paleta de gráficos para informes exportados (PDF/Excel).

Alineada con el dashboard Oceanic: azul #3884C1, naranja #EB8340, navy #002A4B.
Solo aplica a gráficos; tablas y tipografía del informe no cambian.
"""

from __future__ import annotations

BRAND_BLUE = "#3884C1"
BRAND_ORANGE = "#EB8340"
BRAND_NAVY = "#002A4B"
BRAND_BROWN = "#B45212"
BRAND_GREEN = "#10B981"
BRAND_RED = "#E53E3E"

INFORME_CHART_SERIES = [
    BRAND_BLUE,
    BRAND_ORANGE,
    BRAND_GREEN,
    BRAND_NAVY,
    BRAND_BROWN,
    BRAND_RED,
    "#06B6D4",
    "#8B5CF6",
]

INFORME_CHART_PALETTE_EXCEL = [
    {"fill": BRAND_BLUE, "border": "#2C5F8A"},
    {"fill": BRAND_ORANGE, "border": "#C96A2E"},
    {"fill": BRAND_GREEN, "border": "#059669"},
    {"fill": BRAND_NAVY, "border": "#001A33"},
    {"fill": BRAND_BROWN, "border": "#8F4010"},
    {"fill": BRAND_RED, "border": "#C53030"},
    {"fill": "#06B6D4", "border": "#0891B2"},
    {"fill": "#8B5CF6", "border": "#6D28D9"},
]

ESTADO_RESULTADOS_BAR_COLORS = [
    BRAND_GREEN,
    BRAND_RED,
    BRAND_ORANGE,
    BRAND_NAVY,
]

BALANCE_GENERAL_BAR_COLORS = [
    BRAND_BLUE,
    BRAND_ORANGE,
    BRAND_GREEN,
]


def _dona_entry(
    principal: str,
    oscuro: str,
    claro: str,
    bg_light: str,
    bg_dark: str,
    gradiente: str,
) -> dict[str, str]:
    return {
        "principal": principal,
        "oscuro": oscuro,
        "claro": claro,
        "bg_light": bg_light,
        "bg_dark": bg_dark,
        "gradiente": gradiente,
    }


INFORME_DONA_PALETTE = [
    _dona_entry(BRAND_BLUE, "#2C5F8A", "#3884C1", "#E8F4FC", "#C5DCF0", "#5BA3D9"),
    _dona_entry(BRAND_ORANGE, "#C96A2E", "#EB8340", "#FFF2E9", "#FFD9C0", "#F5A066"),
    _dona_entry(BRAND_GREEN, "#047857", "#059669", "#ECFDF5", "#D1FAE5", "#34D399"),
    _dona_entry(BRAND_NAVY, "#001A33", "#002A4B", "#E8EEF4", "#CBD5E1", "#334155"),
    _dona_entry("#6366F1", "#4338CA", "#4F46E5", "#EEF2FF", "#E0E7FF", "#818CF8"),
    _dona_entry("#8B5CF6", "#6D28D9", "#7C3AED", "#F5F3FF", "#EDE9FE", "#A78BFA"),
    _dona_entry("#EC4899", "#BE185D", "#DB2777", "#FDF2F8", "#FCE7F3", "#F472B6"),
    _dona_entry("#14B8A6", "#0F766E", "#0D9488", "#F0FDFA", "#CCFBF1", "#2DD4BF"),
]

INFORME_TOP5_BAR_COLORS = [
    {"color": BRAND_BLUE, "bg_light": "#E8F4FC", "bg_dark": "#C5DCF0"},
    {"color": BRAND_ORANGE, "bg_light": "#FFF2E9", "bg_dark": "#FFD9C0"},
    {"color": BRAND_GREEN, "bg_light": "#ECFDF5", "bg_dark": "#D1FAE5"},
    {"color": BRAND_NAVY, "bg_light": "#E8EEF4", "bg_dark": "#CBD5E1"},
    {"color": BRAND_BROWN, "bg_light": "#FFF7ED", "bg_dark": "#FED7AA"},
]


def informe_chart_color(index: int) -> str:
    return INFORME_CHART_SERIES[index % len(INFORME_CHART_SERIES)]


def excel_column_chart_points(colors: list[str]) -> list[dict]:
    return [{"fill": {"color": color}} for color in colors]
