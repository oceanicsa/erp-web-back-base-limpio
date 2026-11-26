"""Excel comparativo por tercero."""

from __future__ import annotations

from io import BytesIO
from typing import Any

import xlsxwriter

from ewoa.contabilidad.services.comparativo_excel_base import ComparativoExcelBase
from ewoa.cxc.utils.informe_cxc_excel_formats import crear_formatos_informe_cxc

_MAX_COL = 14


class ComparativoTerceroExcelService(ComparativoExcelBase):
    @classmethod
    def export_excel(cls, ctx: dict[str, Any]):
        output = BytesIO()
        wb = xlsxwriter.Workbook(output, {"in_memory": True})
        fmts = crear_formatos_informe_cxc(wb)
        ws = wb.add_worksheet("Comparativo tercero"[:31])
        cls.configurar_hoja(ws, _MAX_COL, {0: 16, 1: 28, 2: 12})

        row = cls.escribir_cabecera(
            ws, 0, ctx, fmts, _MAX_COL, ctx.get("subtitulo_informe") or ""
        )
        row = cls.escribir_filtros(
            ws, row, ctx.get("filtros_filas") or [], fmts, _MAX_COL
        )

        if ctx.get("sin_datos"):
            ws.merge_range(
                row,
                0,
                row,
                _MAX_COL,
                "No hay datos para los filtros seleccionados.",
                fmts["muted"],
            )
            wb.close()
            return cls.respuesta_excel(
                output, f"comparativo_tercero_{ctx.get('anio')}.xlsx"
            )

        meses = ctx.get("meses") or []
        for grupo in ctx.get("grupos") or []:
            row += 1
            ws.merge_range(
                row,
                0,
                row,
                _MAX_COL,
                f"{grupo['cuenta']} — {grupo['nombre_cuenta']}",
                fmts["subtitle"],
            )
            row += 1
            headers = ["NIT", "Tercero", *meses, "Total"]
            for c, h in enumerate(headers):
                ws.write(row, c, h, fmts["th"] if c < 2 else fmts["th_right"])
            row += 1
            for fila in grupo.get("filas") or []:
                ws.write(row, 0, fila.get("nit", ""), fmts["td"])
                ws.write(row, 1, fila.get("descripcion", ""), fmts["td"])
                for i, v in enumerate(fila.get("meses") or []):
                    ws.write_number(row, 2 + i, float(v), fmts["num"])
                ws.write_number(
                    row, 2 + len(meses), float(fila.get("total") or 0), fmts["num"]
                )
                row += 1
            ws.write(row, 0, "Total", fmts["th"])
            ws.write(row, 1, "", fmts["th"])
            for i, v in enumerate(grupo.get("totales_meses") or []):
                ws.write_number(row, 2 + i, float(v), fmts["num"])
            ws.write_number(
                row, 2 + len(meses), float(grupo.get("total_general") or 0), fmts["num"]
            )
            row += 1

        wb.close()
        return cls.respuesta_excel(
            output, f"comparativo_tercero_{ctx.get('anio')}.xlsx"
        )
