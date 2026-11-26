"""
Export Excel — Auxiliar contable.
"""

from __future__ import annotations

import logging
from io import BytesIO
from pathlib import Path
from typing import Any

import xlsxwriter
from django.http import HttpResponse

from ewoa.contabilidad.services.auxiliar_contable_service import (
    AuxiliarContableService,
    TipoSubgrupoAuxiliar,
)
from ewoa.core.utils.informe_tabla_alineacion import (
    ALINEACION_CELDA_INFORME,
    MIME_TIPO_EXCEL,
)
from ewoa.cxc.utils.informe_cxc_excel_formats import (
    ANCHO_CXC_DESCRIPCION,
    ANCHO_CXC_FECHA,
    ANCHO_CXC_MONEDA,
)
from ewoa.utils.formatters import formato_colombiano

logger = logging.getLogger(__name__)

_SHEET = "Auxiliar contable"
_COLOR_TITULO_FONDO = "#e8ecf0"
_COLOR_TITULO_TEXTO = "#404040"
_COLOR_BORDE = "#d1d5db"
_COLOR_GRIS_CLARO = "#f5f5f5"
_COLOR_TEXTO = "#404040"


def _crear_formatos_auxiliar_contable(workbook: xlsxwriter.Workbook) -> dict[str, Any]:
    """
    Encabezados claros, alineados a informes personalizados / PDF genérico.
    """
    return {
        "title": workbook.add_format(
            {
                "bold": True,
                "font_size": 14,
                "font_color": _COLOR_TITULO_TEXTO,
                "bg_color": _COLOR_TITULO_FONDO,
                "align": ALINEACION_CELDA_INFORME,
                "valign": "vcenter",
                "border": 1,
                "border_color": _COLOR_BORDE,
            }
        ),
        "subtitle": workbook.add_format(
            {
                "font_size": 9,
                "font_color": _COLOR_TITULO_TEXTO,
                "bold": True,
                "align": ALINEACION_CELDA_INFORME,
            }
        ),
        "empresa": workbook.add_format(
            {
                "font_size": 9,
                "bold": True,
                "font_color": _COLOR_TITULO_TEXTO,
                "align": ALINEACION_CELDA_INFORME,
            }
        ),
        "th": workbook.add_format(
            {
                "bold": True,
                "font_size": 8,
                "font_color": _COLOR_TITULO_TEXTO,
                "bg_color": _COLOR_TITULO_FONDO,
                "border": 1,
                "border_color": _COLOR_BORDE,
                "align": ALINEACION_CELDA_INFORME,
                "valign": "vcenter",
            }
        ),
        "td": workbook.add_format(
            {
                "font_size": 8,
                "font_color": _COLOR_TEXTO,
                "border": 1,
                "border_color": _COLOR_BORDE,
                "valign": "vcenter",
            }
        ),
        "td_center": workbook.add_format(
            {
                "font_size": 8,
                "font_color": _COLOR_TEXTO,
                "border": 1,
                "border_color": _COLOR_BORDE,
                "align": ALINEACION_CELDA_INFORME,
                "valign": "vcenter",
            }
        ),
        "num": workbook.add_format(
            {
                "font_size": 8,
                "font_color": _COLOR_TEXTO,
                "border": 1,
                "border_color": _COLOR_BORDE,
                "align": ALINEACION_CELDA_INFORME,
                "num_format": "#,##0.00",
            }
        ),
        "section_hdr": workbook.add_format(
            {
                "bold": True,
                "font_size": 9,
                "font_color": _COLOR_TITULO_TEXTO,
                "bg_color": _COLOR_TITULO_FONDO,
                "border": 1,
                "border_color": _COLOR_BORDE,
                "valign": "vcenter",
            }
        ),
        "muted": workbook.add_format(
            {
                "font_size": 8,
                "font_color": "#64748b",
                "italic": True,
                "align": ALINEACION_CELDA_INFORME,
                "valign": "vcenter",
            }
        ),
        "tercero_hdr": workbook.add_format(
            {
                "bold": True,
                "font_size": 8,
                "font_color": _COLOR_TITULO_TEXTO,
                "bg_color": _COLOR_GRIS_CLARO,
                "border": 1,
                "border_color": _COLOR_BORDE,
            }
        ),
    }


def _fmt_money(value) -> str:
    return formato_colombiano(value, 2)


def _num(value) -> float:
    if value is None:
        return 0.0
    return float(value)


class AuxiliarContableExcelService:
    @classmethod
    def export_excel(cls, request) -> HttpResponse:
        bundle = AuxiliarContableService.build_bundle(request)
        ctx = bundle["ctx"]
        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        fmts = _crear_formatos_auxiliar_contable(workbook)
        ws = workbook.add_worksheet(_SHEET[:31])
        ws.set_paper(1)
        ws.set_margins(left=0.4, right=0.4, top=0.5, bottom=0.5)
        ws.set_column(0, 0, ANCHO_CXC_FECHA)
        ws.set_column(1, 1, 10)
        ws.set_column(2, 2, 16)
        ws.set_column(3, 3, ANCHO_CXC_DESCRIPCION)
        ws.set_column(4, 6, ANCHO_CXC_MONEDA)

        max_col = 6
        row = 0
        ws.merge_range(
            row, 0, row, max_col, ctx.get("titulo_informe") or _SHEET, fmts["title"]
        )
        row += 1
        filtros = ctx.get("filtros") or {}
        ws.merge_range(
            row,
            0,
            row,
            max_col,
            (
                f"Fechas {filtros.get('fecha_desde', '')} — "
                f"{filtros.get('fecha_hasta', '')} | "
                f"{filtros.get('presentacion', '')}"
            ),
            fmts["subtitle"],
        )
        row += 2

        empresa = ctx.get("empresa") or {}
        if empresa.get("razon_social"):
            ws.merge_range(
                row, 0, row, max_col, empresa.get("razon_social", ""), fmts["empresa"]
            )
            row += 1

        if ctx.get("sin_datos"):
            ws.merge_range(
                row, 0, row, max_col, ctx.get("mensaje_sin_datos", ""), fmts["muted"]
            )
        else:
            for cuenta in ctx.get("cuentas") or []:
                row = cls._write_cuenta(ws, row, cuenta, fmts, max_col)

        workbook.close()
        output.seek(0)
        filename = Path(bundle["filename_pdf"]).with_suffix(".xlsx").name
        response = HttpResponse(
            output.read(),
            content_type=MIME_TIPO_EXCEL,
        )
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response

    @classmethod
    def _write_cuenta_header(
        cls,
        ws,
        row: int,
        codigo: str,
        descripcion: str,
        saldo_inicial,
        fmts,
        max_col: int,
    ) -> int:
        ws.merge_range(
            row,
            0,
            row,
            max_col,
            f"{codigo} — {descripcion}   Saldo inicial: {_fmt_money(saldo_inicial)}",
            fmts["section_hdr"],
        )
        return row + 1

    @classmethod
    def _write_table_header(cls, ws, row: int, fmts) -> int:
        headers = [
            "Fecha",
            "Tipo doc.",
            "Número",
            "Observación",
            "Débitos",
            "Créditos",
            "Saldo final",
        ]
        for col, title in enumerate(headers):
            ws.write(row, col, title, fmts["th"])
        return row + 1

    @classmethod
    def _write_movimientos(cls, ws, row: int, movimientos, fmts) -> int:
        for mov in movimientos or []:
            ws.write(row, 0, mov.get("fecha", ""), fmts["td"])
            ws.write(row, 1, mov.get("tipo_documento", ""), fmts["td_center"])
            ws.write(row, 2, mov.get("numero", ""), fmts["td"])
            ws.write(row, 3, mov.get("observacion", ""), fmts["td"])
            ws.write_number(row, 4, _num(mov.get("debitos")), fmts["num"])
            ws.write_number(row, 5, _num(mov.get("creditos")), fmts["num"])
            ws.write_number(row, 6, _num(mov.get("saldo_final")), fmts["num"])
            row += 1
        return row

    @classmethod
    def _write_subgrupo_nit(
        cls, ws, row: int, sub: dict[str, Any], fmts, max_col: int, indent: int
    ) -> int:
        pref = "  " * indent
        nit = sub.get("nit") or ""
        desc = sub.get("descripcion") or ""
        saldo = sub.get("saldo_inicial")
        ws.merge_range(
            row,
            0,
            row,
            max_col,
            f"{pref}{nit}  {desc}   Saldo inicial: {_fmt_money(saldo)}",
            fmts["tercero_hdr"],
        )
        row += 1
        if sub.get("movimientos"):
            row = cls._write_table_header(ws, row, fmts)
            row = cls._write_movimientos(ws, row, sub.get("movimientos"), fmts)
        for hijo in sub.get("subgrupos") or []:
            if hijo.get("tipo") == TipoSubgrupoAuxiliar.CENTRO_COSTO:
                row = cls._write_subgrupo_centro(
                    ws, row, hijo, fmts, max_col, indent + 1
                )
            elif hijo.get("tipo") == TipoSubgrupoAuxiliar.TERCERO:
                row = cls._write_subgrupo_nit(ws, row, hijo, fmts, max_col, indent + 1)
        return row + 1

    @classmethod
    def _write_subgrupo_centro(
        cls, ws, row: int, sub: dict[str, Any], fmts, max_col: int, indent: int
    ) -> int:
        pref = "  " * indent
        desc = sub.get("descripcion") or ""
        saldo = sub.get("saldo_inicial")
        ws.merge_range(
            row,
            0,
            row,
            max_col,
            f"{pref}{desc}   Saldo inicial: {_fmt_money(saldo)}",
            fmts["tercero_hdr"],
        )
        row += 1
        if sub.get("movimientos"):
            row = cls._write_table_header(ws, row, fmts)
            row = cls._write_movimientos(ws, row, sub.get("movimientos"), fmts)
        for hijo in sub.get("subgrupos") or []:
            if hijo.get("tipo") == TipoSubgrupoAuxiliar.TERCERO:
                row = cls._write_subgrupo_nit(ws, row, hijo, fmts, max_col, indent + 1)
            elif hijo.get("tipo") == TipoSubgrupoAuxiliar.CENTRO_COSTO:
                row = cls._write_subgrupo_centro(
                    ws, row, hijo, fmts, max_col, indent + 1
                )
        return row + 1

    @classmethod
    def _write_cuenta(
        cls, ws, row: int, cuenta: dict[str, Any], fmts, max_col: int
    ) -> int:
        row = cls._write_cuenta_header(
            ws,
            row,
            cuenta.get("codigo", ""),
            cuenta.get("descripcion", ""),
            cuenta.get("saldo_inicial"),
            fmts,
            max_col,
        )
        if cuenta.get("movimientos"):
            row = cls._write_table_header(ws, row, fmts)
            row = cls._write_movimientos(ws, row, cuenta.get("movimientos"), fmts)
            return row + 1

        for sub in cuenta.get("subgrupos") or []:
            if sub.get("tipo") == TipoSubgrupoAuxiliar.TERCERO:
                row = cls._write_subgrupo_nit(ws, row, sub, fmts, max_col, 1)
            else:
                row = cls._write_subgrupo_centro(ws, row, sub, fmts, max_col, 1)
        return row + 1
