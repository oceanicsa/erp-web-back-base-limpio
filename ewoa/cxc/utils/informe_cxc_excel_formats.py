"""Formatos reutilizables para informes CxC en Excel (xlsxwriter).

Paleta alineada con los PDF de cartera CxC (`cartera_edades.html`, etc.), no con el
kardex de inventario: mismo criterio de “informe corporativo”.
"""

from __future__ import annotations

from typing import Any, Dict

import xlsxwriter

from ewoa.core.utils.informe_tabla_alineacion import ALINEACION_CELDA_INFORME

# Alineado con plantillas PDF CxC cartera por edades
COLOR_AZUL_OSCURO = "#1E3A5F"
COLOR_AZUL_HEADER = "#2C5F8A"
COLOR_GRIS_CLARO = "#F1F5F9"
COLOR_GRIS_MEDIO = "#E2E8F0"
COLOR_GRIS_LABEL = "#64748B"
COLOR_BLANCO = "#FFFFFF"
COLOR_TEXTO = "#334155"

# --- Anchos de columna (xlsxwriter; unidad ≈ ancho de un carácter en Excel) ---
# Los números usan ``num_format`` tipo miles con 2 decimales; si la columna es más
# estrecha que la cadena renderizada, Excel muestra ``########``.
ANCHO_CXC_PREFIJO = 12
ANCHO_CXC_DOC_NUM = 30
ANCHO_CXC_FECHA = 12
ANCHO_CXC_DIAS = 16
ANCHO_CXC_MONEDA = 28
ANCHO_CXC_MONEDA_XL = 38
ANCHO_CXC_BUCKET = 28
ANCHO_CXC_CLIENTE = 26
ANCHO_CXC_DESCRIPCION = 42


def crear_formatos_informe_cxc(workbook: xlsxwriter.Workbook) -> Dict[str, Any]:
    """
    Formatos comunes para hojas de informes CxC.
    """
    return {
        "title": workbook.add_format(
            {
                "bold": True,
                "font_size": 14,
                "font_color": COLOR_BLANCO,
                "bg_color": COLOR_AZUL_OSCURO,
                "align": ALINEACION_CELDA_INFORME,
                "valign": "vcenter",
                "border": 0,
            }
        ),
        "subtitle": workbook.add_format(
            {
                "font_size": 9,
                "font_color": COLOR_AZUL_OSCURO,
                "bold": True,
                "align": ALINEACION_CELDA_INFORME,
            }
        ),
        "empresa": workbook.add_format(
            {
                "font_size": 9,
                "bold": True,
                "font_color": COLOR_AZUL_OSCURO,
                "align": ALINEACION_CELDA_INFORME,
            }
        ),
        "empresa_meta": workbook.add_format(
            {
                "font_size": 8,
                "font_color": COLOR_GRIS_LABEL,
                "align": ALINEACION_CELDA_INFORME,
                "text_wrap": True,
                "valign": "top",
            }
        ),
        "filtro_label": workbook.add_format(
            {
                "bold": True,
                "font_size": 8,
                "font_color": COLOR_AZUL_OSCURO,
                "bg_color": COLOR_GRIS_CLARO,
                "border": 1,
                "border_color": COLOR_GRIS_MEDIO,
                "valign": "vcenter",
            }
        ),
        "filtro_valor": workbook.add_format(
            {
                "font_size": 8,
                "font_color": COLOR_TEXTO,
                "border": 1,
                "border_color": COLOR_GRIS_MEDIO,
                "valign": "vcenter",
                "text_wrap": True,
            }
        ),
        "th": workbook.add_format(
            {
                "bold": True,
                "font_size": 8,
                "font_color": COLOR_BLANCO,
                "bg_color": COLOR_AZUL_OSCURO,
                "border": 1,
                "border_color": COLOR_AZUL_HEADER,
                "align": ALINEACION_CELDA_INFORME,
                "valign": "vcenter",
            }
        ),
        "th_right": workbook.add_format(
            {
                "bold": True,
                "font_size": 8,
                "font_color": COLOR_BLANCO,
                "bg_color": COLOR_AZUL_OSCURO,
                "border": 1,
                "border_color": COLOR_AZUL_HEADER,
                "align": ALINEACION_CELDA_INFORME,
                "valign": "vcenter",
            }
        ),
        "td": workbook.add_format(
            {
                "font_size": 8,
                "font_color": COLOR_TEXTO,
                "border": 1,
                "border_color": COLOR_GRIS_MEDIO,
                "valign": "vcenter",
            }
        ),
        "td_right": workbook.add_format(
            {
                "font_size": 8,
                "font_color": COLOR_TEXTO,
                "border": 1,
                "border_color": COLOR_GRIS_MEDIO,
                "align": ALINEACION_CELDA_INFORME,
                "valign": "vcenter",
            }
        ),
        "td_center": workbook.add_format(
            {
                "font_size": 8,
                "font_color": COLOR_TEXTO,
                "border": 1,
                "border_color": COLOR_GRIS_MEDIO,
                "align": ALINEACION_CELDA_INFORME,
                "valign": "vcenter",
            }
        ),
        "num": workbook.add_format(
            {
                "font_size": 8,
                "font_color": COLOR_TEXTO,
                "border": 1,
                "border_color": COLOR_GRIS_MEDIO,
                "align": ALINEACION_CELDA_INFORME,
                "num_format": "#,##0.00",
            }
        ),
        "total_row": workbook.add_format(
            {
                "bold": True,
                "font_size": 8,
                "font_color": COLOR_AZUL_OSCURO,
                "bg_color": COLOR_GRIS_MEDIO,
                "border": 1,
                "border_color": COLOR_GRIS_LABEL,
                "align": ALINEACION_CELDA_INFORME,
                "num_format": "#,##0.00",
            }
        ),
        "total_label": workbook.add_format(
            {
                "bold": True,
                "font_size": 8,
                "font_color": COLOR_AZUL_OSCURO,
                "bg_color": COLOR_GRIS_MEDIO,
                "border": 1,
                "border_color": COLOR_GRIS_LABEL,
                "align": ALINEACION_CELDA_INFORME,
            }
        ),
        "section_hdr": workbook.add_format(
            {
                "bold": True,
                "font_size": 9,
                "font_color": COLOR_BLANCO,
                "bg_color": COLOR_AZUL_OSCURO,
                "valign": "vcenter",
            }
        ),
        "muted": workbook.add_format(
            {
                "font_size": 8,
                "font_color": COLOR_GRIS_LABEL,
                "italic": True,
                "align": ALINEACION_CELDA_INFORME,
                "valign": "vcenter",
            }
        ),
        "tercero_hdr": workbook.add_format(
            {
                "bold": True,
                "font_size": 8,
                "font_color": COLOR_AZUL_OSCURO,
                "bg_color": COLOR_GRIS_CLARO,
                "border": 1,
                "border_color": COLOR_GRIS_MEDIO,
            }
        ),
    }
