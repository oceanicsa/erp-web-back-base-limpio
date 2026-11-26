"""Export Excel — Informe compras de activos fijos (HU-AF-04)."""

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from typing import Any

import xlsxwriter
from django.http import HttpResponse

from ewoa.cxc.utils.informe_cxc_excel_formats import (
    ANCHO_CXC_DESCRIPCION,
    ANCHO_CXC_MONEDA,
    crear_formatos_informe_cxc,
)

_MAX_COL = 10
_SHEET = "Compras activos fijos"


def _float_dec(val: Any) -> float:
    if val is None:
        return 0.0
    try:
        return float(val)
    except (TypeError, ValueError):
        return 0.0


class InformeComprasActivoFijoExcelService:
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
            0: 11,
            1: 12,
            2: 16,
            3: 14,
            4: 16,
            5: ANCHO_CXC_DESCRIPCION,
            6: 10,
            7: ANCHO_CXC_MONEDA,
            8: 9,
            9: ANCHO_CXC_MONEDA,
            10: ANCHO_CXC_MONEDA,
        }
        for c in range(0, _MAX_COL + 1):
            ws.set_column(c, c, anchos.get(c, 12))

        row = cls._cabecera(ws, fmts, ctx)
        row = cls._filtros(ws, fmts, ctx, row)
        if ctx.get("filtros_filas"):
            row += 1
        cls._cuerpo(ws, fmts, ctx, row)

        workbook.close()
        output.seek(0)
        nombre = ctx.get("nombre_excel") or "compras_activos_fijos.xlsx"
        resp = HttpResponse(
            output.read(),
            content_type=(
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ),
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
                ws.merge_range(row, 1, row, 4, str(va), fmts["filtro_valor"])
            if b:
                ws.write(row, 5, b, fmts["filtro_label"])
                ws.merge_range(row, 6, row, _MAX_COL, str(vb), fmts["filtro_valor"])
            row += 1
        return row

    @classmethod
    def _cuerpo(
        cls, ws, fmts: dict[str, Any], ctx: dict[str, Any], start_row: int
    ) -> None:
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
            return

        heads = [
            "Fecha",
            "N° factura",
            "Tercero",
            "Tipo activo fijo",
            "Activo fijo",
            "Cantidad",
            "Valor unitario",
            "Descuento",
            "% IVA",
            "Valor IVA",
            "Valor total",
        ]
        for c, h in enumerate(heads):
            fmt = fmts["th_right"] if c >= 5 else fmts["th"]
            ws.write(row, c, h, fmt)
        row += 1

        grupo_header = fmts.get("filtro_label", fmts["td"])
        grupos = ctx.get("grupos") or []
        if not grupos and ctx.get("filas"):
            # Fallback si el contexto aún no trae grupos.
            grupos = [
                {
                    "bodega": "",
                    "filas": ctx["filas"],
                    "subtotales": ctx.get("totales") or {},
                }
            ]

        for grupo in grupos:
            nombre = grupo.get("bodega") or "Sin bodega"
            ws.merge_range(row, 0, row, _MAX_COL, f"Bodega: {nombre}", grupo_header)
            row += 1
            for f in grupo.get("filas") or []:
                ws.write(row, 0, f.get("fecha_fmt") or "", fmts["td_center"])
                ws.write(row, 1, f.get("numero_factura") or "", fmts["td"])
                ws.write(row, 2, f.get("tercero") or "", fmts["td"])
                ws.write(row, 3, f.get("tipo_activo_fijo") or "", fmts["td"])
                ws.write(row, 4, f.get("activo_fijo") or "", fmts["td"])
                ws.write_number(row, 5, _float_dec(f.get("cantidad")), fmts["num"])
                ws.write_number(
                    row, 6, _float_dec(f.get("valor_unitario")), fmts["num"]
                )
                ws.write_number(
                    row, 7, _float_dec(f.get("descuento_total")), fmts["num"]
                )
                ws.write_number(
                    row, 8, _float_dec(f.get("porcentaje_iva")), fmts["num"]
                )
                ws.write_number(row, 9, _float_dec(f.get("valor_iva")), fmts["num"])
                ws.write_number(row, 10, _float_dec(f.get("valor_total")), fmts["num"])
                row += 1

            subt = grupo.get("subtotales") or {}
            ws.merge_range(row, 0, row, 6, f"Subtotal {nombre}", fmts["total_row"])
            ws.write_number(
                row, 7, _float_dec(subt.get("descuento")), fmts["total_row"]
            )
            ws.write(row, 8, "", fmts["total_row"])
            ws.write_number(row, 9, _float_dec(subt.get("iva")), fmts["total_row"])
            ws.write_number(row, 10, _float_dec(subt.get("total")), fmts["total_row"])
            row += 1

        totales = ctx.get("totales") or {}
        descuento = _float_dec(totales.get("descuento"))
        iva = _float_dec(totales.get("iva"))
        tot = _float_dec(totales.get("total"))
        ws.merge_range(row, 0, row, 6, "Total general", fmts["total_row"])
        ws.write_number(row, 7, descuento, fmts["total_row"])
        ws.write(row, 8, "", fmts["total_row"])
        ws.write_number(row, 9, iva, fmts["total_row"])
        ws.write_number(row, 10, tot, fmts["total_row"])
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
