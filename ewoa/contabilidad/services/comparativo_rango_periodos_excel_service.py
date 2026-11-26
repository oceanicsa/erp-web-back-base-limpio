"""Excel comparativo cuentas rango períodos."""

from __future__ import annotations

from io import BytesIO
from typing import Any

import xlsxwriter

from ewoa.contabilidad.services.comparativo_excel_base import ComparativoExcelBase
from ewoa.cxc.utils.informe_cxc_excel_formats import crear_formatos_informe_cxc

_MAX_COL = 8


class ComparativoRangoPeriodosExcelService(ComparativoExcelBase):
    @classmethod
    def _write_arbol(cls, ws, nodos, row, fmts, col_offset=2):
        for nodo in nodos or []:
            indent = " " * (int(nodo.get("indent", 0)) * 2)
            ws.write(row, 0, f"{indent}{nodo.get('cuenta', '')}", fmts["td"])
            ws.write(row, 1, f"{indent}{nodo.get('nombre_cuenta', '')}", fmts["td"])
            for i, v in enumerate(nodo.get("valores") or []):
                ws.write_number(row, col_offset + i, float(v), fmts["num"])
            row += 1
            row = cls._write_arbol(ws, nodo.get("hijos"), row, fmts, col_offset)
        return row

    @classmethod
    def export_excel(cls, ctx: dict[str, Any]):
        output = BytesIO()
        wb = xlsxwriter.Workbook(output, {"in_memory": True})
        fmts = crear_formatos_informe_cxc(wb)
        ws = wb.add_worksheet("Rango períodos"[:31])
        cls.configurar_hoja(ws, _MAX_COL, {0: 16, 1: 32})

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
            p = ctx["params"]
            nombre = f"comparativo_rango_{p['modo']}_{p['anio']}{p['mes_inicial']:02d}_{p['mes_final']:02d}.xlsx"
            return cls.respuesta_excel(output, nombre)

        meses = ctx.get("meses") or []
        for bloque in ctx.get("bloques") or []:
            row += 1
            if bloque.get("centro"):
                ws.merge_range(
                    row,
                    0,
                    row,
                    _MAX_COL,
                    f"Centro: {bloque['centro']}",
                    fmts["subtitle"],
                )
                row += 1
            elif bloque.get("tipo") == "total_general":
                ws.merge_range(row, 0, row, _MAX_COL, "Total general", fmts["subtitle"])
                row += 1

            headers = ["Cuenta", "Nombre", *meses]
            for c, h in enumerate(headers):
                ws.write(row, c, h, fmts["th"] if c < 2 else fmts["th_right"])
            row += 1

            if bloque.get("filas_arbol"):
                row = cls._write_arbol(ws, bloque["filas_arbol"], row, fmts)
            elif bloque.get("filas"):
                for fila in bloque["filas"]:
                    ws.write(row, 0, fila.get("cuenta", ""), fmts["td"])
                    ws.write(row, 1, fila.get("nombre_cuenta", ""), fmts["td"])
                    for i, v in enumerate(fila.get("valores") or []):
                        ws.write_number(row, 2 + i, float(v), fmts["num"])
                    row += 1
                    for hijo in fila.get("hijos") or []:
                        ws.write(row, 0, f"  {hijo.get('cuenta', '')}", fmts["td"])
                        ws.write(row, 1, hijo.get("nombre_cuenta", ""), fmts["td"])
                        for i, v in enumerate(hijo.get("valores") or []):
                            ws.write_number(row, 2 + i, float(v), fmts["num"])
                        row += 1

            if bloque.get("totales_meses"):
                ws.write(row, 0, "Total", fmts["th"])
                ws.write(row, 1, "", fmts["th"])
                for i, v in enumerate(bloque["totales_meses"]):
                    ws.write_number(row, 2 + i, float(v), fmts["num"])
                row += 1

        wb.close()
        p = ctx["params"]
        nombre = f"comparativo_rango_{p['modo']}_{p['anio']}{p['mes_inicial']:02d}_{p['mes_final']:02d}.xlsx"
        return cls.respuesta_excel(output, nombre)
