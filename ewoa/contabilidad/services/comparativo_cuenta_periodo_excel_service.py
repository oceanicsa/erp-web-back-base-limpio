"""Excel comparativo cuenta período."""

from __future__ import annotations

from io import BytesIO
from typing import Any

import xlsxwriter

from ewoa.contabilidad.services.comparativo_excel_base import ComparativoExcelBase
from ewoa.cxc.utils.informe_cxc_excel_formats import crear_formatos_informe_cxc

_MAX_COL = 5


class ComparativoCuentaPeriodoExcelService(ComparativoExcelBase):
    @classmethod
    def export_excel(cls, ctx: dict[str, Any]):
        output = BytesIO()
        wb = xlsxwriter.Workbook(output, {"in_memory": True})
        fmts = crear_formatos_informe_cxc(wb)
        ws = wb.add_worksheet("Cuenta período"[:31])
        cls.configurar_hoja(ws, _MAX_COL, {0: 16, 1: 36, 2: 14, 3: 14, 4: 14, 5: 10})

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
            p1, p2 = ctx["params"]["periodo_1"], ctx["params"]["periodo_2"]
            nombre = (
                f"comparativo_cuenta_periodo_{p1[0]}{p1[1]:02d}_{p2[0]}{p2[1]:02d}.xlsx"
            )
            return cls.respuesta_excel(output, nombre)

        headers = [
            "Cuenta",
            "Nombre",
            ctx.get("etiqueta_periodo_1", "Período 1"),
            ctx.get("etiqueta_periodo_2", "Período 2"),
            "Diferencia",
            "%",
        ]
        for c, h in enumerate(headers):
            ws.write(row, c, h, fmts["th_right"] if c >= 2 else fmts["th"])
        row += 1
        for fila in ctx.get("filas_planas") or []:
            indent = " " * (int(fila.get("indent", 0)) * 2)
            ws.write(row, 0, f"{indent}{fila.get('cuenta', '')}", fmts["td"])
            ws.write(row, 1, f"{indent}{fila.get('nombre_cuenta', '')}", fmts["td"])
            ws.write_number(row, 2, float(fila.get("periodo_1") or 0), fmts["num"])
            ws.write_number(row, 3, float(fila.get("periodo_2") or 0), fmts["num"])
            ws.write_number(row, 4, float(fila.get("diferencia") or 0), fmts["num"])
            if fila.get("porcentaje") is not None:
                ws.write_number(row, 5, float(fila["porcentaje"]), fmts["num"])
            row += 1

        wb.close()
        p1, p2 = ctx["params"]["periodo_1"], ctx["params"]["periodo_2"]
        nombre = (
            f"comparativo_cuenta_periodo_{p1[0]}{p1[1]:02d}_{p2[0]}{p2[1]:02d}.xlsx"
        )
        return cls.respuesta_excel(output, nombre)
