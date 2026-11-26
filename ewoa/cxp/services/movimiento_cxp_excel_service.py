"""
Export Excel — Movimiento CxP (misma URL que el PDF de consulta).

Misma fuente de datos que el PDF (`MovimientoCxpService.build_bundle_pdf_consulta`).
Parámetro: ``excel=true`` (mismos query params que ``imprimir``).
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from typing import Any, Dict

import xlsxwriter
from django.http import HttpResponse

from ewoa.cxc.utils.informe_cxc_excel_formats import (
    ANCHO_CXC_FECHA,
    ANCHO_CXC_MONEDA_XL,
    crear_formatos_informe_cxc,
)
from ewoa.cxp.services.movimiento_cxp_service import MovimientoCxpService

logger = logging.getLogger(__name__)

_MAX_COL = 8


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


class MovimientoCxpExcelService:
    """Excel de movimiento CxP (tabla plana alineada al PDF carta)."""

    @classmethod
    def export_excel_consulta(cls, request) -> HttpResponse:
        bundle = MovimientoCxpService.build_bundle_pdf_consulta(request)
        ctx: Dict[str, Any] = bundle["ctx"]
        nombre = _xlsx_filename(bundle["filename_pdf"])

        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        fmts = crear_formatos_informe_cxc(workbook)
        ws = workbook.add_worksheet("Movimiento CxP"[:31])
        ws.set_paper(1)
        ws.set_margins(left=0.4, right=0.4, top=0.5, bottom=0.5)

        widths = {
            0: 18,
            1: ANCHO_CXC_FECHA,
            2: ANCHO_CXC_FECHA,
            3: 12,
            4: 36,
            5: 22,
            6: 20,
            7: ANCHO_CXC_MONEDA_XL,
            8: ANCHO_CXC_MONEDA_XL,
        }
        for c in range(0, _MAX_COL + 1):
            ws.set_column(c, c, widths.get(c, 14))

        row = cls._write_header(ws, fmts, ctx)
        row = cls._write_filtros(ws, fmts, ctx, row)
        row += 1
        cls._write_body(ws, fmts, ctx, row)

        workbook.close()
        output.seek(0)
        resp = HttpResponse(
            output.read(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = f'attachment; filename="{nombre}"'
        logger.info("Excel movimiento CxP generado: %s", nombre)
        return resp

    @classmethod
    def _write_header(cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any]) -> int:
        empresa = ctx.get("empresa") or {}
        row = 0
        titulo = str(ctx.get("titulo_informe") or "Movimiento cuentas por pagar")
        ws.merge_range(row, 0, row, _MAX_COL, titulo, fmts["title"])
        row += 1
        razon = str(empresa.get("razon_social") or "").strip()
        nit_txt = empresa.get("nit") or "N/A"
        fg = ctx.get("fecha_generacion")
        gen_txt = fg.strftime("%d/%m/%Y %H:%M") if fg else ""
        bloque = f"{razon}\nNit: {nit_txt}\n{gen_txt}".strip() or "—"
        ws.merge_range(row, 0, row, _MAX_COL, bloque, fmts["empresa_meta"])
        row += 2
        return row

    @classmethod
    def _write_filtros(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], row: int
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
            _MAX_COL,
            f"{_fmt_date(fi)} al {_fmt_date(ff)}",
            fmts["filtro_valor"],
        )
        row += 1
        ws.write(row, 0, "Modo", fmts["filtro_label"])
        ws.merge_range(row, 1, row, _MAX_COL, modo, fmts["filtro_valor"])
        row += 1
        return row

    @classmethod
    def _write_body(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], start_row: int
    ) -> None:
        row = start_row
        if ctx.get("sin_datos"):
            ws.merge_range(
                row,
                0,
                row,
                _MAX_COL,
                "Sin datos para los filtros indicados.",
                fmts["muted"],
            )
            return
        heads = [
            "Obligación",
            "Fecha",
            "Venc.",
            "Días venc.",
            "Proveedor",
            "Forma pago",
            "Ciudad",
            "Valor",
            "Saldo",
        ]
        for c, h in enumerate(heads):
            fmt = fmts["th_right"] if c >= 7 else fmts["th"]
            ws.write(row, c, h, fmt)
        row += 1
        for r in ctx.get("rows") or []:
            nit = str(r.get("nit") or "").strip()
            ter = str(r.get("tercero") or "").strip()
            prov = f"{nit} {ter}".strip()
            ws.write(row, 0, str(r.get("numero_obligacion") or ""), fmts["td"])
            ws.write(row, 1, _fmt_date(r.get("fecha")), fmts["td_center"])
            ws.write(row, 2, _fmt_date(r.get("fecha_vencimiento")), fmts["td_center"])
            ws.write(
                row,
                3,
                str(r.get("dias_vencido") if r.get("dias_vencido") is not None else ""),
                fmts["td_center"],
            )
            ws.write(row, 4, prov, fmts["td"])
            ws.write(row, 5, str(r.get("forma_pago") or ""), fmts["td"])
            ws.write(row, 6, str(r.get("ciudad") or ""), fmts["td"])
            ws.write_number(row, 7, _float_dec(r.get("valor")), fmts["num"])
            ws.write_number(row, 8, _float_dec(r.get("saldo")), fmts["num"])
            row += 1
