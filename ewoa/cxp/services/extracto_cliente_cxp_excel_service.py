"""
Export Excel — Extracto de proveedores (CxP).

Misma fuente de datos que el PDF (`ExtractoClienteCxpService.build_informe_bundle`).
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Sequence

import xlsxwriter
from django.http import HttpResponse

from ewoa.cxc.utils.informe_cxc_excel_formats import (
    ANCHO_CXC_CLIENTE,
    ANCHO_CXC_DESCRIPCION,
    ANCHO_CXC_DOC_NUM,
    ANCHO_CXC_FECHA,
    ANCHO_CXC_MONEDA,
    ANCHO_CXC_MONEDA_XL,
    ANCHO_CXC_PREFIJO,
    crear_formatos_informe_cxc,
)
from ewoa.cxp.services.extracto_cliente_cxp_service import ExtractoClienteCxpService
from ewoa.utils.formatters import formato_colombiano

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


class ExtractoClienteCxpExcelService:
    """Genera Excel del extracto a partir del mismo bundle que el PDF."""

    @classmethod
    def export_excel(cls, request) -> HttpResponse:
        bundle = ExtractoClienteCxpService.build_informe_bundle(request)
        ctx: Dict[str, Any] = bundle["ctx"]
        presentacion: str = bundle["presentacion"]
        nombre = _xlsx_filename(bundle["filename_pdf"])

        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        fmts = crear_formatos_informe_cxc(workbook)

        if presentacion == "completo":
            cls._write_workbook_completo(workbook, fmts, ctx)
        else:
            sheet = {
                "clientes": "Resumen clientes",
                "cliente-factura": "Detalle facturas",
                "pagos-abonos": "Pagos y abonos",
            }.get(presentacion, "Extracto")
            ws = workbook.add_worksheet(sheet[:31])
            ws.set_paper(1)
            ws.set_margins(left=0.4, right=0.4, top=0.5, bottom=0.5)
            max_col = cls._max_col_for(presentacion)
            cls._set_column_widths(ws, presentacion, max_col)
            row = cls._write_header_block(ws, fmts, ctx, max_col)
            row = cls._write_filtros_extracto(ws, fmts, ctx, max_col, row)
            row += 1
            if ctx.get("sin_datos"):
                ws.merge_range(
                    row,
                    0,
                    row,
                    max_col,
                    "Sin datos para los filtros indicados.",
                    fmts["muted"],
                )
            elif presentacion == "clientes":
                row = cls._sheet_resumen_clientes(ws, fmts, ctx, max_col, row)
            elif presentacion == "cliente-factura":
                row = cls._sheet_detalle_facturas(ws, fmts, ctx, max_col, row)
            else:  # pagos-abonos
                row = cls._sheet_pagos_abonos(ws, fmts, ctx, max_col, row)

        workbook.close()
        output.seek(0)
        resp = HttpResponse(
            output.read(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = f'attachment; filename="{nombre}"'
        logger.info(
            "Excel extracto proveedor CxP generado: %s (%s)", nombre, presentacion
        )
        return resp

    @classmethod
    def _max_col_for(cls, presentacion: str) -> int:
        if presentacion == "clientes":
            return 6
        if presentacion == "pagos-abonos":
            return 6
        return 7  # cliente-factura (anchos hasta G/H)

    @classmethod
    def _set_column_widths(cls, ws, presentacion: str, max_col: int) -> None:
        if presentacion == "clientes":
            widths = {
                0: 14,
                1: ANCHO_CXC_CLIENTE,
                2: 12,
                3: ANCHO_CXC_MONEDA_XL,
                4: ANCHO_CXC_MONEDA_XL,
                5: ANCHO_CXC_MONEDA_XL,
                6: ANCHO_CXC_MONEDA_XL,
            }
        elif presentacion == "pagos-abonos":
            widths = {
                0: ANCHO_CXC_CLIENTE,
                1: ANCHO_CXC_DOC_NUM,
                2: ANCHO_CXC_PREFIJO,
                3: 14,
                4: ANCHO_CXC_FECHA,
                5: ANCHO_CXC_DESCRIPCION,
                6: ANCHO_CXC_MONEDA_XL,
            }
        else:
            widths = {
                0: ANCHO_CXC_DOC_NUM,
                1: ANCHO_CXC_FECHA,
                2: ANCHO_CXC_FECHA,
                3: 22,
                4: ANCHO_CXC_MONEDA_XL,
                5: ANCHO_CXC_MONEDA_XL,
                6: ANCHO_CXC_MONEDA_XL,
                7: ANCHO_CXC_MONEDA_XL,
            }
        for c in range(0, max_col + 1):
            ws.set_column(c, c, widths.get(c, ANCHO_CXC_MONEDA))

    @classmethod
    def _write_header_block(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], max_col: int
    ) -> int:
        empresa = ctx.get("empresa") or {}
        row = 0
        ws.merge_range(
            row, 0, row, max_col, ctx.get("titulo_informe") or "Extracto", fmts["title"]
        )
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
    def _write_filtros_extracto(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], max_col: int, row: int
    ) -> int:
        """Igual que las plantillas PDF del extracto: solo rango de fechas y, si aplica, factura."""
        filtros = ctx.get("filtros") or {}
        filas_kv: List[tuple[str, str]] = [
            (
                "Rango de fechas",
                f"{filtros.get('fecha_inicial', '')} al {filtros.get('fecha_final', '')}",
            ),
        ]
        nf = ctx.get("numero_factura")
        if nf not in (None, ""):
            filas_kv.append(("Factura", str(nf)))
        for label, valor in filas_kv:
            ws.write(row, 0, label, fmts["filtro_label"])
            ws.merge_range(row, 1, row, max_col, str(valor), fmts["filtro_valor"])
            row += 1
        return row

    @classmethod
    def _sheet_resumen_clientes(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], max_col: int, row: int
    ) -> int:
        filas: Sequence[Dict[str, Any]] = ctx.get("filas") or []
        headers = [
            "Nit",
            "Proveedor",
            "Cant.",
            "Saldo ant.",
            "Nuevos créditos",
            "Abonos",
            "Saldo final",
        ]
        for c, h in enumerate(headers):
            fmt = fmts["th_right"] if c >= 3 else fmts["th"]
            ws.write(row, c, h, fmt)
        row += 1
        for fl in filas:
            ws.write(row, 0, str(fl.get("nit") or ""), fmts["td"])
            ws.write(row, 1, str(fl.get("cliente") or ""), fmts["td"])
            ws.write_number(
                row, 2, int(fl.get("cant_facturas") or 0), fmts["td_center"]
            )
            ws.write_number(row, 3, _float_dec(fl.get("saldo_anterior")), fmts["num"])
            ws.write_number(row, 4, _float_dec(fl.get("nuevos_creditos")), fmts["num"])
            ws.write_number(row, 5, _float_dec(fl.get("abonos")), fmts["num"])
            ws.write_number(row, 6, _float_dec(fl.get("saldo_final")), fmts["num"])
            row += 1
        tot = ctx.get("totales") or {}
        ws.merge_range(row, 0, row, 1, "Total general", fmts["total_label"])
        ws.write_number(row, 2, int(tot.get("cant_facturas") or 0), fmts["total_row"])
        ws.write_number(
            row, 3, _float_dec(tot.get("saldo_anterior")), fmts["total_row"]
        )
        ws.write_number(
            row, 4, _float_dec(tot.get("nuevos_creditos")), fmts["total_row"]
        )
        ws.write_number(row, 5, _float_dec(tot.get("abonos")), fmts["total_row"])
        ws.write_number(row, 6, _float_dec(tot.get("saldo_final")), fmts["total_row"])
        return row + 1

    @classmethod
    def _sheet_detalle_facturas(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], max_col: int, start_row: int
    ) -> int:
        row = start_row
        terceros: Sequence[Dict[str, Any]] = ctx.get("terceros") or []
        for t in terceros:
            nit = str(t.get("nit") or "")
            desc = str(t.get("descripcion") or "")
            ws.merge_range(
                row, 0, row, max_col, f"Proveedor: {nit}  {desc}", fmts["tercero_hdr"]
            )
            row += 1
            ws.write(row, 0, "Saldo anterior", fmts["filtro_label"])
            ws.write_number(row, 1, _float_dec(t.get("saldo_anterior")), fmts["num"])
            ws.write(row, 2, "Nuevos créditos", fmts["filtro_label"])
            ws.write_number(row, 3, _float_dec(t.get("nuevos_creditos")), fmts["num"])
            ws.write(row, 4, "Abonos", fmts["filtro_label"])
            ws.write_number(row, 5, _float_dec(t.get("abonos")), fmts["num"])
            ws.write(row, 6, "Saldo final", fmts["filtro_label"])
            ws.write_number(row, 7, _float_dec(t.get("saldo_final")), fmts["num"])
            row += 1
            hdrs = [
                "Documento",
                "Fecha",
                "Vence",
                "Forma pago",
                "Saldo ant.",
                "Abonos",
                "Nota cred.",
                "Saldo final",
            ]
            for c, h in enumerate(hdrs):
                ws.write(row, c, h, fmts["th_right"] if c >= 4 else fmts["th"])
            row += 1
            for f in t.get("facturas") or []:
                doc = f"{f.get('tipo_documento_cod') or ''} - {f.get('prefijo')}-{f.get('numero')}"
                ws.write(row, 0, doc, fmts["td"])
                ws.write(row, 1, _fmt_date(f.get("fecha")), fmts["td_center"])
                ws.write(
                    row, 2, _fmt_date(f.get("fecha_vencimiento")), fmts["td_center"]
                )
                ws.write(row, 3, str(f.get("forma_pago_desc") or ""), fmts["td"])
                ws.write_number(
                    row, 4, _float_dec(f.get("saldo_anterior")), fmts["num"]
                )
                ws.write_number(row, 5, _float_dec(f.get("abonos")), fmts["num"])
                ws.write_number(
                    row, 6, _float_dec(f.get("nuevos_creditos")), fmts["num"]
                )
                ws.write_number(row, 7, _float_dec(f.get("saldo_final")), fmts["num"])
                row += 1
                for mov in f.get("recibos_notas") or []:
                    obs = str(mov.get("descripcion") or "")
                    if mov.get("anulado"):
                        obs = f"{obs} (Anulado)"
                    line = (
                        f"  Recibo {mov.get('prefijo')}-{mov.get('numero_recibo')} "
                        f"{_fmt_date(mov.get('fecha'))}  {formato_colombiano(mov.get('valor_pagado'), 2)}"
                    )
                    ws.merge_range(row, 0, row, max_col, line, fmts["td"])
                    row += 1
            row += 1
        return row

    @classmethod
    def _sheet_pagos_abonos(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], max_col: int, start_row: int
    ) -> int:
        row = start_row
        filas: Sequence[Dict[str, Any]] = ctx.get("filas") or []
        headers = [
            "Proveedor",
            "Factura",
            "Prefijo",
            "Número rec.",
            "Fecha",
            "Observaciones",
            "Valor",
        ]
        for c, h in enumerate(headers):
            fmt = fmts["th_right"] if c == 6 else fmts["th"]
            ws.write(row, c, h, fmt)
        row += 1
        for fl in filas:
            cli = (
                f"{fl.get('cliente_nit') or ''} {fl.get('cliente_desc') or ''}".strip()
            )
            fac = f"{fl.get('factura') or ''} ({fl.get('tipo_factura') or ''})"
            ws.write(row, 0, cli, fmts["td"])
            ws.write(row, 1, fac, fmts["td"])
            ws.write(row, 2, str(fl.get("prefijo") or ""), fmts["td"])
            ws.write(row, 3, str(fl.get("numero_recibo") or ""), fmts["td_right"])
            ws.write(row, 4, _fmt_date(fl.get("fecha")), fmts["td_center"])
            obs = str(fl.get("observacion") or "")
            if fl.get("anulado"):
                obs = f"{obs} (Anulado)"
            ws.write(row, 5, obs, fmts["td"])
            ws.write_number(row, 6, _float_dec(fl.get("valor")), fmts["num"])
            row += 1
        tot = ctx.get("totales") or {}
        ws.merge_range(row, 0, row, 5, "Total valor", fmts["total_label"])
        ws.write_number(row, 6, _float_dec(tot.get("valor")), fmts["total_row"])
        return row + 1

    @classmethod
    def _write_workbook_completo(
        cls,
        workbook: xlsxwriter.Workbook,
        fmts: Dict[str, Any],
        ctx: Dict[str, Any],
    ) -> None:
        for name, writer, pres_key, max_col in (
            ("Resumen", cls._fill_sheet_resumen, "clientes", 6),
            ("Detalle", cls._fill_sheet_detalle_completo, "cliente-factura", 7),
            ("Pagos", cls._fill_sheet_pagos_completo, "pagos-abonos", 6),
        ):
            ws = workbook.add_worksheet(name[:31])
            ws.set_paper(1)
            ws.set_margins(left=0.4, right=0.4, top=0.5, bottom=0.5)
            cls._set_column_widths(ws, pres_key, max_col)
            row = cls._write_header_block(ws, fmts, ctx, max_col)
            row = cls._write_filtros_extracto(ws, fmts, ctx, max_col, row)
            row += 1
            writer(ws, fmts, ctx, max_col, row)

    @classmethod
    def _fill_sheet_resumen(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], max_col: int, row: int
    ) -> None:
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
        cls._sheet_resumen_clientes(ws, fmts, ctx, max_col, row)

    @classmethod
    def _fill_sheet_detalle_completo(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], max_col: int, row: int
    ) -> None:
        det = ctx.get("detalle") or {}
        sub = {**ctx, "terceros": det.get("terceros") or []}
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
        cls._sheet_detalle_facturas(ws, fmts, sub, max_col, row)

    @classmethod
    def _fill_sheet_pagos_completo(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], max_col: int, row: int
    ) -> None:
        pag = ctx.get("pagos") or {}
        sub = {
            **ctx,
            "filas": pag.get("filas") or [],
            "totales": pag.get("totales") or {},
        }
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
        cls._sheet_pagos_abonos(ws, fmts, sub, max_col, row)
