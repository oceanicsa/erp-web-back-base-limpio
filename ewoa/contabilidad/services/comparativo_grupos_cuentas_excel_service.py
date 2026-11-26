"""Excel comparativo grupos de cuentas."""

from __future__ import annotations

from io import BytesIO
from typing import Any

import xlsxwriter

from ewoa.contabilidad.services.comparativo_excel_base import ComparativoExcelBase
from ewoa.cxc.utils.informe_cxc_excel_formats import crear_formatos_informe_cxc

_MAX_COL = 4


class ComparativoGruposCuentasExcelService(ComparativoExcelBase):
    @classmethod
    def export_excel(cls, ctx: dict[str, Any]):
        output = BytesIO()
        wb = xlsxwriter.Workbook(output, {"in_memory": True})
        fmts = crear_formatos_informe_cxc(wb)
        ws = wb.add_worksheet("Grupos cuentas"[:31])
        cls.configurar_hoja(ws, _MAX_COL, {0: 18, 1: 16, 2: 16, 3: 16, 4: 12})

        row = cls.escribir_cabecera(
            ws, 0, ctx, fmts, _MAX_COL, ctx.get("subtitulo_informe") or ""
        )
        row = cls.escribir_filtros(
            ws, row, ctx.get("filtros_filas") or [], fmts, _MAX_COL
        )

        etq1 = ctx.get("etiqueta_grupo_1") or "Grupo 1"
        etq2 = ctx.get("etiqueta_grupo_2") or "Grupo 2"
        headers = ["Mes", etq1, etq2, "Diferencia", "%"]
        # Ampliar columnas si las etiquetas son largas
        ws.set_column(1, 2, max(16, min(42, max(len(etq1), len(etq2)) + 2)))
        for c, h in enumerate(headers):
            ws.write(row, c, h, fmts["th_right"] if c else fmts["th"])
        row += 1
        for fila in ctx.get("filas") or []:
            ws.write(row, 0, fila.get("mes_nombre", ""), fmts["td"])
            ws.write_number(row, 1, float(fila.get("grupo_1") or 0), fmts["num"])
            ws.write_number(row, 2, float(fila.get("grupo_2") or 0), fmts["num"])
            ws.write_number(row, 3, float(fila.get("diferencia") or 0), fmts["num"])
            if fila.get("porcentaje") is not None:
                ws.write_number(row, 4, float(fila["porcentaje"]), fmts["num"])
            row += 1
        totales = ctx.get("totales") or {}
        ws.write(row, 0, "Total", fmts["th"])
        ws.write_number(row, 1, float(totales.get("grupo_1") or 0), fmts["num"])
        ws.write_number(row, 2, float(totales.get("grupo_2") or 0), fmts["num"])
        ws.write_number(row, 3, float(totales.get("diferencia") or 0), fmts["num"])
        if totales.get("porcentaje") is not None:
            ws.write_number(row, 4, float(totales["porcentaje"]), fmts["num"])

        wb.close()
        anio = ctx["params"]["periodo"][0]
        return cls.respuesta_excel(output, f"comparativo_grupos_cuentas_{anio}.xlsx")
