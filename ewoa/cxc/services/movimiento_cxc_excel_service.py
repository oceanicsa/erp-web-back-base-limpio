"""
Export Excel — Movimiento de cartera CxC (consulta e informes PDF asociados).

Misma fuente de datos que los PDF (`MovimientoCxcService.build_bundle_pdf_*`).
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, Sequence

import xlsxwriter
from django.http import HttpResponse

from ewoa.cxc.services.movimiento_cxc_service import MovimientoCxcService
from ewoa.cxc.utils.informe_cxc_excel_formats import (
    ANCHO_CXC_CLIENTE,
    ANCHO_CXC_DESCRIPCION,
    ANCHO_CXC_DIAS,
    ANCHO_CXC_FECHA,
    ANCHO_CXC_MONEDA_XL,
    crear_formatos_informe_cxc,
)

logger = logging.getLogger(__name__)


def _fmt_date(d: date | datetime | None) -> str:
    if d is None:
        return ""
    if isinstance(d, datetime):
        return d.strftime("%d/%m/%Y")
    if isinstance(d, date):
        return d.strftime("%d/%m/%Y")
    return str(d)


def _xlsx_filename(pdf_name: str) -> str:
    return Path(pdf_name).with_suffix(".xlsx").name


def _float_dec(val: Any) -> float:
    if val is None:
        return 0.0
    try:
        return float(val)
    except (TypeError, ValueError):
        return 0.0


class MovimientoCxcExcelService:
    """Excel de movimiento CxC (mismos bundles que los PDF)."""

    @classmethod
    def export_excel_consulta(cls, request) -> HttpResponse:
        b = MovimientoCxcService.build_bundle_pdf_consulta(request)
        return cls._build_response(
            b, "movimiento_consulta", cls._write_body_consulta_o_factura
        )

    @classmethod
    def export_excel_total_cliente(cls, request) -> HttpResponse:
        b = MovimientoCxcService.build_bundle_pdf_total_cliente(request)
        return cls._build_response(
            b, "movimiento_total_cliente", cls._write_body_total_cliente
        )

    @classmethod
    def export_excel_cliente_factura(cls, request) -> HttpResponse:
        b = MovimientoCxcService.build_bundle_pdf_cliente_factura(request)
        return cls._build_response(
            b, "movimiento_cliente_factura", cls._write_body_consulta_o_factura
        )

    @classmethod
    def export_excel_relacion_tipo(cls, request) -> HttpResponse:
        b = MovimientoCxcService.build_bundle_pdf_relacion_tipo(request)
        return cls._build_response(
            b, "movimiento_relacion_tipo", cls._write_body_relacion_tipo
        )

    @classmethod
    def _build_response(
        cls,
        bundle: Dict[str, Any],
        log_key: str,
        body_writer,
    ) -> HttpResponse:
        ctx: Dict[str, Any] = bundle["ctx"]
        nombre = _xlsx_filename(bundle["filename_pdf"])
        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        fmts = crear_formatos_informe_cxc(workbook)
        max_col = cls._max_col_for_writer(body_writer)
        ws = workbook.add_worksheet("Movimiento CxC"[:31])
        ws.set_paper(1)
        ws.set_margins(left=0.4, right=0.4, top=0.5, bottom=0.5)
        cls._set_column_widths(ws, max_col, body_writer)
        row = cls._write_header_movimiento(ws, fmts, ctx, max_col)
        row = cls._write_filtros_movimiento(ws, fmts, ctx, max_col, row)
        row += 1
        body_writer(ws, fmts, ctx, max_col, row)
        workbook.close()
        output.seek(0)
        resp = HttpResponse(
            output.read(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = f'attachment; filename="{nombre}"'
        logger.info("Excel movimiento CxC generado: %s (%s)", nombre, log_key)
        return resp

    @staticmethod
    def _max_col_for_writer(body_writer) -> int:
        if body_writer is MovimientoCxcExcelService._write_body_total_cliente:
            return 7
        if body_writer is MovimientoCxcExcelService._write_body_relacion_tipo:
            return 5
        return 7  # consulta / cliente-factura (8 columnas 0..7)

    @staticmethod
    def _set_column_widths(ws, max_col: int, body_writer) -> None:
        if body_writer is MovimientoCxcExcelService._write_body_relacion_tipo:
            widths = {
                0: 32,
                1: 22,
                2: 24,
                3: 14,
                4: ANCHO_CXC_MONEDA_XL,
                5: ANCHO_CXC_MONEDA_XL,
            }
        elif body_writer is MovimientoCxcExcelService._write_body_total_cliente:
            widths = {
                0: 36,
                1: 14,
                2: ANCHO_CXC_MONEDA_XL,
                3: ANCHO_CXC_MONEDA_XL,
                4: 16,
                5: 16,
                6: 16,
                7: 16,
            }
        else:
            # Consulta / total cliente / cliente-factura: importes en 6–7 o 2–3
            widths = {
                0: ANCHO_CXC_CLIENTE,
                1: ANCHO_CXC_FECHA,
                2: ANCHO_CXC_FECHA,
                3: ANCHO_CXC_DIAS,
                4: 22,
                5: ANCHO_CXC_DESCRIPCION,
                6: ANCHO_CXC_MONEDA_XL,
                7: ANCHO_CXC_MONEDA_XL,
            }
        for c in range(0, max_col + 1):
            ws.set_column(c, c, widths.get(c, ANCHO_CXC_MONEDA_XL))

    @classmethod
    def _write_header_movimiento(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], max_col: int
    ) -> int:
        empresa = ctx.get("empresa") or {}
        row = 0
        titulo = str(ctx.get("titulo_informe") or "Movimiento de cartera")
        ws.merge_range(row, 0, row, max_col, titulo, fmts["title"])
        row += 1
        razon = str(empresa.get("razon_social") or "").strip()
        nit_txt = empresa.get("nit") or "N/A"
        fg = ctx.get("fecha_generacion")
        gen_txt = fg.strftime("%d/%m/%Y %H:%M") if fg else ""
        bloque_emp = f"{razon}\nNit: {nit_txt}\n{gen_txt}".strip() or "—"
        ws.merge_range(row, 0, row, max_col, bloque_emp, fmts["empresa_meta"])
        row += 2
        return row

    @classmethod
    def _write_filtros_movimiento(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], max_col: int, row: int
    ) -> int:
        filtros = ctx.get("filtros") or {}
        fi = filtros.get("fecha_inicial")
        ff = filtros.get("fecha_final")
        modo = str(filtros.get("modo") or "")
        ws.write(row, 0, "Rango de fechas", fmts["filtro_label"])
        ws.merge_range(
            row,
            1,
            row,
            max_col,
            f"{_fmt_date(fi)} al {_fmt_date(ff)}",
            fmts["filtro_valor"],
        )
        row += 1
        ws.write(row, 0, "Modo", fmts["filtro_label"])
        ws.merge_range(row, 1, row, max_col, modo, fmts["filtro_valor"])
        row += 1
        return row

    @classmethod
    def _write_body_consulta_o_factura(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], max_col: int, start_row: int
    ) -> None:
        row = start_row
        if ctx.get("sin_datos"):
            ws.merge_range(
                row,
                0,
                row,
                max_col,
                "Sin datos para los filtros indicados.",
                fmts["muted"],
            )
            return
        clientes: Sequence[Dict[str, Any]] = ctx.get("clientes") or []
        for cliente in clientes:
            hdr = (
                f"Cliente: {cliente.get('nit') or ''} {cliente.get('tercero') or ''}   "
                f"Ciudad: {cliente.get('ciudad') or ''}   Vendedor: {cliente.get('vendedor') or ''}"
            )
            ws.merge_range(row, 0, row, max_col, hdr, fmts["tercero_hdr"])
            row += 1
            heads = [
                "Factura",
                "Fecha",
                "Fecha venc.",
                "Días venc.",
                "Forma pago",
                "Descripción",
                "Valor",
                "Saldo",
            ]
            for c, h in enumerate(heads):
                fmt = fmts["th_right"] if c >= 6 else fmts["th"]
                ws.write(row, c, h, fmt)
            row += 1
            for r in cliente.get("facturas") or []:
                ws.write(row, 0, str(r.get("numero_factura") or ""), fmts["td"])
                ws.write(row, 1, _fmt_date(r.get("fecha")), fmts["td_center"])
                ws.write(
                    row, 2, _fmt_date(r.get("fecha_vencimiento")), fmts["td_center"]
                )
                ws.write(
                    row,
                    3,
                    str(
                        r.get("dias_vencido")
                        if r.get("dias_vencido") is not None
                        else ""
                    ),
                    fmts["td_center"],
                )
                ws.write(row, 4, str(r.get("forma_pago") or ""), fmts["td"])
                ws.write(row, 5, str(r.get("descripcion") or ""), fmts["td"])
                ws.write_number(row, 6, _float_dec(r.get("valor")), fmts["num"])
                ws.write_number(row, 7, _float_dec(r.get("saldo")), fmts["num"])
                row += 1
            ws.merge_range(row, 0, row, 4, "", fmts["total_label"])
            ws.write(row, 5, "Total cliente", fmts["total_label"])
            ws.write_number(
                row, 6, _float_dec(cliente.get("total_valor")), fmts["total_row"]
            )
            ws.write_number(
                row, 7, _float_dec(cliente.get("total_saldo")), fmts["total_row"]
            )
            row += 2
        totales = ctx.get("totales") or {}
        ws.merge_range(row, 0, row, 5, "Total general — Valor", fmts["total_label"])
        ws.write_number(row, 6, _float_dec(totales.get("valor")), fmts["total_row"])
        row += 1
        ws.merge_range(row, 0, row, 5, "Total general — Saldo", fmts["total_label"])
        ws.write_number(row, 7, _float_dec(totales.get("saldo")), fmts["total_row"])

    @classmethod
    def _write_body_total_cliente(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], max_col: int, start_row: int
    ) -> None:
        row = start_row
        if ctx.get("sin_datos"):
            ws.merge_range(
                row,
                0,
                row,
                max_col,
                "Sin datos para los filtros indicados.",
                fmts["muted"],
            )
            return
        heads = [
            "Cliente",
            "Cant. facturas",
            "Valor",
            "Saldo",
            "Pag. al día",
            "Pag. anticip.",
            "Pag. atras.",
            "Sin abonos",
        ]
        for c, h in enumerate(heads):
            fmt = fmts["th_right"] if c >= 2 else fmts["th"]
            ws.write(row, c, h, fmt)
        row += 1
        for cli in ctx.get("clientes") or []:
            nombre = f"{cli.get('nit') or ''} {cli.get('tercero') or ''}".strip()
            ws.write(row, 0, nombre, fmts["td"])
            ws.write_number(
                row, 1, int(cli.get("cant_facturas") or 0), fmts["td_center"]
            )
            ws.write_number(row, 2, _float_dec(cli.get("valor")), fmts["num"])
            ws.write_number(row, 3, _float_dec(cli.get("saldo")), fmts["num"])
            ws.write_number(
                row, 4, int(cli.get("cant_pagadas_dia") or 0), fmts["td_center"]
            )
            ws.write_number(
                row, 5, int(cli.get("cant_pagadas_anticipada") or 0), fmts["td_center"]
            )
            ws.write_number(
                row, 6, int(cli.get("cant_pagadas_atrasada") or 0), fmts["td_center"]
            )
            ws.write_number(
                row, 7, int(cli.get("cant_sin_abonos") or 0), fmts["td_center"]
            )
            row += 1
        tot = ctx.get("totales") or {}
        ws.write(row, 0, "Total general", fmts["total_label"])
        ws.write_number(row, 1, int(tot.get("cant_facturas") or 0), fmts["total_row"])
        ws.write_number(row, 2, _float_dec(tot.get("valor")), fmts["total_row"])
        ws.write_number(row, 3, _float_dec(tot.get("saldo")), fmts["total_row"])
        ws.write_number(
            row, 4, int(tot.get("cant_pagadas_dia") or 0), fmts["total_row"]
        )
        ws.write_number(
            row, 5, int(tot.get("cant_pagadas_anticipada") or 0), fmts["total_row"]
        )
        ws.write_number(
            row, 6, int(tot.get("cant_pagadas_atrasada") or 0), fmts["total_row"]
        )
        ws.write_number(row, 7, int(tot.get("cant_sin_abonos") or 0), fmts["total_row"])

    @classmethod
    def _write_body_relacion_tipo(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], max_col: int, start_row: int
    ) -> None:
        row = start_row
        ws.merge_range(
            row,
            0,
            row,
            max_col,
            "Agrupamiento por estado de pago (al día, anticipada, atrasada, sin abonos, parcial).",
            fmts["subtitle"],
        )
        row += 2
        if ctx.get("sin_datos"):
            ws.merge_range(
                row,
                0,
                row,
                max_col,
                "Sin datos para los filtros indicados.",
                fmts["muted"],
            )
            return
        for grupo in ctx.get("grupos") or []:
            ws.merge_range(
                row,
                0,
                row,
                max_col,
                str(grupo.get("estado") or ""),
                fmts["section_hdr"],
            )
            row += 1
            heads = ["Cliente", "Ciudad", "Vendedor", "Cant.", "Valor", "Saldo"]
            for c, h in enumerate(heads):
                fmt = fmts["th_right"] if c >= 4 else fmts["th"]
                ws.write(row, c, h, fmt)
            row += 1
            for r in grupo.get("rows") or []:
                cli = f"{r.get('nit') or ''} {r.get('tercero') or ''}".strip()
                ws.write(row, 0, cli, fmts["td"])
                ws.write(row, 1, str(r.get("ciudad") or ""), fmts["td"])
                ws.write(row, 2, str(r.get("vendedor") or ""), fmts["td"])
                ws.write_number(row, 3, 1, fmts["td_center"])
                ws.write_number(row, 4, _float_dec(r.get("valor")), fmts["num"])
                ws.write_number(row, 5, _float_dec(r.get("saldo")), fmts["num"])
                row += 1
            ws.merge_range(
                row,
                0,
                row,
                2,
                f"Total {grupo.get('estado') or ''}",
                fmts["total_label"],
            )
            ws.write_number(row, 3, int(grupo.get("cant") or 0), fmts["total_row"])
            ws.write_number(row, 4, _float_dec(grupo.get("valor")), fmts["total_row"])
            ws.write_number(row, 5, _float_dec(grupo.get("saldo")), fmts["total_row"])
            row += 2
        tot = ctx.get("totales") or {}
        ws.merge_range(row, 0, row, 2, "Total general", fmts["section_hdr"])
        ws.write(row, 3, "Cantidad", fmts["th"])
        ws.write(row, 4, "Valor", fmts["th_right"])
        ws.write(row, 5, "Saldo", fmts["th_right"])
        row += 1
        ws.merge_range(row, 0, row, 2, "", fmts["td"])
        ws.write_number(row, 3, int(tot.get("cant") or 0), fmts["num"])
        ws.write_number(row, 4, _float_dec(tot.get("valor")), fmts["num"])
        ws.write_number(row, 5, _float_dec(tot.get("saldo")), fmts["num"])
