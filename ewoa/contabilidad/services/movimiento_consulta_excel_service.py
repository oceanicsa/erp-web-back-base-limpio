"""
Export Excel — Consulta de movimientos contables.
"""

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from typing import Any

import xlsxwriter
from django.http import HttpResponse

from ewoa.contabilidad.services.movimiento_consulta_service import (
    MovimientoConsultaService,
)
from ewoa.core.utils.informe_tabla_alineacion import (
    ALINEACION_CELDA_INFORME,
    MIME_TIPO_EXCEL,
)
from ewoa.cxc.utils.informe_cxc_excel_formats import crear_formatos_informe_cxc

_MAX_COL = 13
_COLOR_CREDITO = "#DC2626"


def _agregar_formatos_movimiento(
    workbook: xlsxwriter.Workbook, fmts: dict[str, Any]
) -> dict[str, Any]:
    """
    Formatos específicos del informe de movimientos (crédito en rojo).
    """
    fmts = dict(fmts)
    fmts["num_credito"] = workbook.add_format(
        {
            "font_size": 8,
            "font_color": _COLOR_CREDITO,
            "border": 1,
            "border_color": "#E2E8F0",
            "align": ALINEACION_CELDA_INFORME,
            "num_format": "#,##0.00",
        }
    )
    return fmts


def _float_dec(val: Any) -> float:
    if val is None:
        return 0.0
    try:
        return float(val)
    except (TypeError, ValueError):
        return 0.0


class MovimientoConsultaExcelService:
    @classmethod
    def export_excel(cls, request) -> HttpResponse:
        bundle = MovimientoConsultaService.build_excel_bundle(request)
        ctx: dict[str, Any] = bundle["ctx"]
        nombre = bundle["filename"]

        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        fmts = _agregar_formatos_movimiento(
            workbook, crear_formatos_informe_cxc(workbook)
        )
        ws = workbook.add_worksheet("Movimientos"[:31])
        ws.set_paper(1)
        ws.set_margins(left=0.4, right=0.4, top=0.5, bottom=0.5)

        anchos = {
            0: 6,
            1: 6,
            2: 6,
            3: 10,
            4: 12,
            5: 12,
            6: 14,
            7: 14,
            8: 28,
            9: 10,
            10: 14,
            11: 24,
            12: 14,
            13: 28,
        }
        for c in range(0, _MAX_COL + 1):
            ws.set_column(c, c, anchos.get(c, 14))

        row = cls._escribir_cabecera(ws, fmts, ctx)
        row = cls._escribir_filtros(ws, fmts, ctx, row)
        row += 1
        cls._escribir_cuerpo(ws, fmts, ctx, row)

        workbook.close()
        output.seek(0)
        resp = HttpResponse(
            output.read(),
            content_type=MIME_TIPO_EXCEL,
        )
        resp["Content-Disposition"] = f'attachment; filename="{nombre}"'
        return resp

    @classmethod
    def _escribir_cabecera(cls, ws, fmts: dict[str, Any], ctx: dict[str, Any]) -> int:
        empresa = ctx.get("empresa") or {}
        row = 0
        titulo = str(ctx.get("titulo_informe") or "Consulta de movimientos contables")
        ws.merge_range(row, 0, row, _MAX_COL, titulo, fmts["title"])
        row += 1
        subtitulo = str(ctx.get("subtitulo_informe") or "")
        if subtitulo:
            ws.merge_range(row, 0, row, _MAX_COL, subtitulo, fmts["subtitle"])
            row += 1
        razon = str(empresa.get("razon_social") or "").strip()
        nit_txt = empresa.get("nit") or "N/A"
        fg = ctx.get("fecha_generacion")
        gen_txt = fg.strftime("%d/%m/%Y %H:%M") if isinstance(fg, datetime) else ""
        bloque = f"{razon}\nNit: {nit_txt}\n{gen_txt}".strip() or "—"
        ws.merge_range(row, 0, row, _MAX_COL, bloque, fmts["empresa_meta"])
        return row + 2

    @classmethod
    def _escribir_filtros(
        cls, ws, fmts: dict[str, Any], ctx: dict[str, Any], row: int
    ) -> int:
        for fila in ctx.get("filtros_filas") or []:
            a, va = fila[0], fila[1]
            b, vb = (fila[2], fila[3]) if len(fila) >= 4 else ("", "")
            ws.write(row, 0, a, fmts["filtro_label"])
            ws.merge_range(row, 1, row, 6, str(va), fmts["filtro_valor"])
            if b:
                ws.write(row, 7, b, fmts["filtro_label"])
                ws.merge_range(row, 8, row, _MAX_COL, str(vb), fmts["filtro_valor"])
            row += 1
        return row + 1

    @classmethod
    def _escribir_cuerpo(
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
            "Año",
            "Mes",
            "Día",
            "Tipo doc.",
            "Prefijo",
            "Nº documento",
            "Débito",
            "Crédito",
            "Observación",
            "Centro costo",
            "Cuenta",
            "Desc. cuenta",
            "NIT",
            "Tercero",
        ]
        for c, h in enumerate(heads):
            fmt = fmts["th_right"] if c in (6, 7) else fmts["th"]
            ws.write(row, c, h, fmt)
        row += 1

        for r in ctx.get("rows") or []:
            es_debito = str(r.get("debito_credito") or "").upper() == "D"
            es_credito = str(r.get("debito_credito") or "").upper() == "C"
            valor = _float_dec(r.get("valor"))

            ws.write(row, 0, r.get("anio", ""), fmts["td_center"])
            ws.write(row, 1, r.get("mes", ""), fmts["td_center"])
            ws.write(row, 2, r.get("dia", ""), fmts["td_center"])
            ws.write(row, 3, str(r.get("tipo_documento") or ""), fmts["td"])
            ws.write(row, 4, str(r.get("prefijo") or ""), fmts["td"])
            ws.write(row, 5, str(r.get("numero_documento") or ""), fmts["td"])
            if es_debito:
                ws.write_number(row, 6, valor, fmts["num"])
            else:
                ws.write(row, 6, "", fmts["td_center"])
            if es_credito:
                ws.write_number(row, 7, valor, fmts["num_credito"])
            else:
                ws.write(row, 7, "", fmts["td_center"])
            ws.write(row, 8, str(r.get("observacion") or ""), fmts["td"])
            ws.write(row, 9, str(r.get("centro_costo") or ""), fmts["td"])
            ws.write(row, 10, str(r.get("cuenta") or ""), fmts["td"])
            ws.write(row, 11, str(r.get("cuenta_desc") or ""), fmts["td"])
            nit = r.get("nit")
            ws.write(row, 12, str(nit) if nit is not None else "", fmts["td"])
            ws.write(row, 13, str(r.get("nit_descripcion") or ""), fmts["td"])
            row += 1

        totales = ctx.get("totales") or {}
        ws.merge_range(row, 0, row, 5, "Totales", fmts["th"])
        ws.write_number(row, 6, _float_dec(totales.get("debitos")), fmts["num"])
        ws.write_number(
            row, 7, _float_dec(totales.get("creditos")), fmts["num_credito"]
        )
        ws.write(row, 8, f"Registros: {totales.get('registros', 0)}", fmts["td"])
