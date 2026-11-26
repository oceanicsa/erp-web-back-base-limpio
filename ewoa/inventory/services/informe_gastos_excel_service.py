"""Export Excel — Informe de gastos (HU-03).

Tabla sin columna % Part.; la participación va en gráfico de dona por categoría.
"""

# Plantilla xlsxwriter compartida entre informes de inventario.
# pylint: disable=duplicate-code

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from typing import Any

import xlsxwriter
from django.http import HttpResponse

from ewoa.core.utils.informe_tabla_alineacion import MIME_TIPO_EXCEL
from ewoa.cxc.utils.informe_cxc_excel_formats import (
    ANCHO_CXC_DESCRIPCION,
    ANCHO_CXC_MONEDA,
    crear_formatos_informe_cxc,
)

_MAX_COL = 5
_SHEET = "Informe de gastos"


def _float_dec(val: Any) -> float:
    if val is None:
        return 0.0
    try:
        return float(val)
    except (TypeError, ValueError):
        return 0.0


class InformeGastosExcelService:
    @classmethod
    def export_excel(cls, ctx: dict[str, Any]) -> HttpResponse:
        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        fmts = crear_formatos_informe_cxc(workbook)
        ws = workbook.add_worksheet(_SHEET[:31])
        ws.set_paper(1)
        ws.set_portrait()
        ws.set_margins(left=0.4, right=0.4, top=0.5, bottom=0.5)

        anchos = {
            0: ANCHO_CXC_DESCRIPCION,
            1: 18,
            2: ANCHO_CXC_MONEDA,
            3: ANCHO_CXC_MONEDA,
            4: ANCHO_CXC_MONEDA,
            5: ANCHO_CXC_MONEDA,
        }
        for c in range(0, _MAX_COL + 1):
            ws.set_column(c, c, anchos.get(c, 12))

        row = cls._cabecera(ws, fmts, ctx)
        row = cls._filtros(ws, fmts, ctx, row)
        if ctx.get("filtros_filas"):
            row += 1
        row = cls._cuerpo(ws, fmts, ctx, row)
        if not ctx.get("sin_datos"):
            cls._insertar_grafico_participacion(workbook, ws, fmts, row, ctx)

        workbook.close()
        output.seek(0)
        nombre = ctx.get("nombre_excel") or "informe_gastos.xlsx"
        resp = HttpResponse(
            output.read(),
            content_type=(MIME_TIPO_EXCEL),
        )
        resp["Content-Disposition"] = f'attachment; filename="{nombre}"'
        return resp

    @classmethod
    def _cabecera(cls, ws, fmts: dict[str, Any], ctx: dict[str, Any]) -> int:
        empresa = ctx.get("empresa") or {}
        row = 0
        titulo = str(ctx.get("titulo_informe") or _SHEET)
        ws.merge_range(row, 0, row, _MAX_COL, titulo, fmts["title"])
        row += 1
        razon = str(empresa.get("razon_social") or "").strip()
        nit_txt = empresa.get("nit") or "N/A"
        fg = ctx.get("fecha_generacion")
        gen_txt = fg.strftime("%d/%m/%Y %H:%M") if isinstance(fg, datetime) else ""
        bloque = f"{razon}\nNit: {nit_txt}\n{gen_txt}".strip() or "—"
        ws.merge_range(row, 0, row, _MAX_COL, bloque, fmts["empresa_meta"])
        return row + 2

    @classmethod
    def _filtros(cls, ws, fmts: dict[str, Any], ctx: dict[str, Any], row: int) -> int:
        for fila in ctx.get("filtros_filas") or []:
            a, va = fila[0], fila[1]
            b, vb = (fila[2], fila[3]) if len(fila) >= 4 else ("", "")
            if a:
                ws.write(row, 0, a, fmts["filtro_label"])
                ws.merge_range(row, 1, row, 3, str(va), fmts["filtro_valor"])
            if b:
                ws.write(row, 4, b, fmts["filtro_label"])
                ws.merge_range(row, 5, row, _MAX_COL, str(vb), fmts["filtro_valor"])
            row += 1
        return row

    @classmethod
    def _cuerpo(
        cls, ws, fmts: dict[str, Any], ctx: dict[str, Any], start_row: int
    ) -> int:
        row = start_row
        if ctx.get("sin_datos"):
            ws.merge_range(
                row,
                0,
                row,
                _MAX_COL,
                "No hay datos para los filtros seleccionados.",
                fmts["muted"],
            )
            return row + 1

        heads = [
            "Gasto",
            "Categoría",
            "Valor base",
            "IVA",
            "Imp. consumo",
            "Total",
        ]
        for c, h in enumerate(heads):
            fmt = fmts["th_right"] if c >= 2 else fmts["th"]
            ws.write(row, c, h, fmt)
        row += 1

        for grupo in ctx.get("grupos") or []:
            ws.merge_range(
                row,
                0,
                row,
                _MAX_COL,
                f"Categoría: {grupo.get('categoria') or 'Sin categoría'}",
                fmts.get("filtro_label", fmts["td"]),
            )
            row += 1
            for f in grupo.get("filas") or []:
                ws.write(row, 0, f.get("gasto") or "", fmts["td"])
                ws.write(row, 1, f.get("categoria") or "", fmts["td"])
                ws.write_number(row, 2, _float_dec(f.get("valor_base")), fmts["num"])
                ws.write_number(row, 3, _float_dec(f.get("valor_iva")), fmts["num"])
                ws.write_number(row, 4, _float_dec(f.get("valor_consumo")), fmts["num"])
                ws.write_number(row, 5, _float_dec(f.get("valor_total")), fmts["num"])
                row += 1
            st = grupo.get("subtotales") or {}
            ws.write(row, 0, "Subtotal categoría", fmts["total_row"])
            ws.write(row, 1, "", fmts["total_row"])
            ws.write_number(row, 2, _float_dec(st.get("valor_base")), fmts["total_row"])
            ws.write_number(row, 3, _float_dec(st.get("valor_iva")), fmts["total_row"])
            ws.write_number(
                row, 4, _float_dec(st.get("valor_consumo")), fmts["total_row"]
            )
            ws.write_number(
                row, 5, _float_dec(st.get("valor_total")), fmts["total_row"]
            )
            row += 1

        totales = ctx.get("totales") or {}
        ws.write(row, 0, "Total general", fmts["total_row"])
        ws.write(row, 1, "", fmts["total_row"])
        ws.write_number(
            row, 2, _float_dec(totales.get("valor_base")), fmts["total_row"]
        )
        ws.write_number(row, 3, _float_dec(totales.get("valor_iva")), fmts["total_row"])
        ws.write_number(
            row, 4, _float_dec(totales.get("valor_consumo")), fmts["total_row"]
        )
        ws.write_number(row, 5, _float_dec(totales.get("total")), fmts["total_row"])
        row += 1

        total_reg = int(
            totales.get("total_registros") or ctx.get("total_registros") or 0
        )
        ws.merge_range(
            row,
            0,
            row,
            _MAX_COL,
            f"Total registros: {total_reg}",
            fmts.get("subtitle", fmts["td"]),
        )
        return row + 2

    @classmethod
    def _insertar_grafico_participacion(
        cls,
        workbook: xlsxwriter.Workbook,
        ws,
        fmts: dict[str, Any],
        row: int,
        ctx: dict[str, Any],
    ) -> int:
        """
        Dona con participación % por categoría (misma idea que el SVG del PDF).
        """
        series = ctx.get("grafico_participacion") or []
        if not series:
            return row

        titulo_fmt = workbook.add_format(
            {
                "font_name": "Calibri",
                "bold": True,
                "font_size": 11,
                "font_color": "#404040",
                "bottom": 2,
                "bottom_color": "#404040",
            }
        )
        ws.merge_range(
            row,
            0,
            row,
            _MAX_COL,
            "  Distribución por categoría (% participación)",
            titulo_fmt,
        )
        row += 1

        ws_data = workbook.add_worksheet("_ChartGastos")
        ws_data.hide()
        ws_data.write_string(0, 0, "Categoría")
        ws_data.write_string(0, 1, "Valor")
        points = []
        for i, item in enumerate(series):
            r = i + 1
            ws_data.write_string(r, 0, str(item.get("categoria") or ""))
            ws_data.write_number(r, 1, _float_dec(item.get("valor_total")))
            color = str(item.get("color") or "#10b981")
            points.append({"fill": {"color": color}})

        last = len(series)
        chart = workbook.add_chart({"type": "doughnut"})
        chart.set_title(
            {
                "name": "Participación por categoría",
                "name_font": {
                    "name": "Calibri",
                    "size": 12,
                    "bold": True,
                    "color": "#404040",
                },
            }
        )
        chart.set_style(10)
        chart.set_size({"width": 480, "height": 320})
        chart.add_series(
            {
                "name": "Participación",
                "categories": ["_ChartGastos", 1, 0, last, 0],
                "values": ["_ChartGastos", 1, 1, last, 1],
                "points": points,
                "data_labels": {
                    "percentage": True,
                    "category": True,
                    "value": False,
                    "separator": "\n",
                    "font": {
                        "name": "Calibri",
                        "size": 9,
                        "bold": True,
                        "color": "#404040",
                    },
                    "position": "best_fit",
                },
            }
        )
        chart.set_legend(
            {
                "position": "bottom",
                "font": {"name": "Calibri", "size": 9, "color": "#404040"},
            }
        )
        chart.set_rotation(90)
        ws.insert_chart(row, 1, chart, {"x_offset": 10, "y_offset": 5})
        return row + 18
