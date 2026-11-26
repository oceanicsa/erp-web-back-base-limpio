"""Utilidades Excel compartidas para informes comparativos."""

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from typing import Any, Sequence

from django.http import HttpResponse


class ComparativoExcelBase:
    @classmethod
    def escribir_cabecera(
        cls,
        ws,
        row: int,
        ctx: dict[str, Any],
        fmts: dict,
        max_col: int,
        subtitulo: str,
    ) -> int:
        ws.merge_range(
            row, 0, row, max_col, ctx.get("titulo_informe") or "", fmts["title"]
        )
        row += 1
        ws.merge_range(row, 0, row, max_col, subtitulo, fmts["subtitle"])
        row += 1
        empresa = ctx.get("empresa") or {}
        razon = str(empresa.get("razon_social") or "").strip()
        nit_txt = empresa.get("nit") or "N/A"
        fg = ctx.get("fecha_generacion")
        gen_txt = fg.strftime("%d/%m/%Y %H:%M") if isinstance(fg, datetime) else ""
        bloque_emp = f"{razon}\nNit: {nit_txt}\n{gen_txt}".strip() or "—"
        ws.merge_range(row, 0, row, max_col, bloque_emp, fmts["empresa_meta"])
        return row + 2

    @classmethod
    def escribir_filtros(
        cls,
        ws,
        row: int,
        filtros_filas: Sequence[Sequence[str]],
        fmts: dict,
        max_col: int,
    ) -> int:
        for fila in filtros_filas:
            a, va = fila[0], fila[1]
            if len(fila) >= 4 and fila[2]:
                b, vb = fila[2], fila[3]
            else:
                b, vb = "", ""
            ws.write(row, 0, a, fmts["filtro_label"])
            ws.merge_range(row, 1, row, 2, str(va), fmts["filtro_valor"])
            if b:
                ws.write(row, 3, b, fmts["filtro_label"])
                ws.merge_range(row, 4, row, max_col, str(vb), fmts["filtro_valor"])
            else:
                ws.merge_range(row, 3, row, max_col, "", fmts["filtro_valor"])
            row += 1
        return row + 1

    @staticmethod
    def respuesta_excel(output: BytesIO, nombre: str) -> HttpResponse:
        output.seek(0)
        resp = HttpResponse(
            output.read(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = f'attachment; filename="{nombre}"'
        return resp

    @staticmethod
    def configurar_hoja(
        ws, max_col: int, anchos: dict[int, float] | None = None
    ) -> None:
        ws.set_paper(1)
        ws.set_margins(left=0.4, right=0.4, top=0.5, bottom=0.5)
        for c in range(0, max_col + 1):
            ws.set_column(c, c, (anchos or {}).get(c, 14))
