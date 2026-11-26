"""
Export Excel — Cartera por edades (CxC).

Misma fuente de datos que el PDF (`CarteraEdadesCxcService.build_report_context`).
Presentación en xlsxwriter con secciones equivalentes al HTML del informe.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from io import BytesIO
from typing import List, Sequence

import xlsxwriter
from django.http import HttpResponse

from ewoa.cxc.services.cartera_edades_cxc_service import CarteraEdadesCxcService
from ewoa.cxc.utils.informe_cxc_excel_formats import (
    ANCHO_CXC_BUCKET,
    ANCHO_CXC_DIAS,
    ANCHO_CXC_DOC_NUM,
    ANCHO_CXC_FECHA,
    ANCHO_CXC_MONEDA,
    ANCHO_CXC_MONEDA_XL,
    ANCHO_CXC_PREFIJO,
    crear_formatos_informe_cxc,
)
from ewoa.utils.formatters import formato_colombiano

logger = logging.getLogger(__name__)

_SHEET = "Cartera por edades"


def _fmt_date(d: date | datetime | None) -> str:
    if d is None:
        return ""
    if isinstance(d, datetime):
        return d.strftime("%d/%m/%Y")
    if isinstance(d, date):
        return d.strftime("%d/%m/%Y")
    return str(d)


def _max_col_idx(bucket_labels: Sequence[str]) -> int:
    """Último índice de columna usado en merges de cabecera / filtros (0-based)."""
    n = len(bucket_labels)
    return max(11, 8 + max(n, 1))


def _set_column_widths(ws, max_col: int) -> None:
    """
    Anchos mínimos para que valores grandes no aparezcan como ########
    (Excel oculta el número si no cabe en la columna).
    """
    # Tabla de facturas: prefijo, número, fechas, importes, plazo, vencido, a vencer
    widths = {
        0: ANCHO_CXC_PREFIJO,
        1: ANCHO_CXC_DOC_NUM,
        2: ANCHO_CXC_FECHA,
        3: ANCHO_CXC_FECHA,
        4: ANCHO_CXC_MONEDA_XL,
        5: ANCHO_CXC_MONEDA_XL,
        6: ANCHO_CXC_DIAS,
        7: ANCHO_CXC_MONEDA_XL,
        8: ANCHO_CXC_MONEDA_XL,
    }
    for c in range(0, max_col + 1):
        w = widths.get(c, ANCHO_CXC_BUCKET)
        ws.set_column(c, c, w)


class CarteraEdadesCxcExcelService:
    """Genera Excel de cartera por edades a partir del contexto del PDF."""

    @classmethod
    def export_excel(cls, request) -> HttpResponse:
        ctx = CarteraEdadesCxcService.build_report_context(request)
        filtros = ctx["filtros"]
        empresa = ctx["empresa"] or {}
        bucket_labels: List[str] = list(ctx.get("bucket_labels") or [])
        max_col = _max_col_idx(bucket_labels)

        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        fmts = crear_formatos_informe_cxc(workbook)
        ws = workbook.add_worksheet(_SHEET[:31])
        ws.set_paper(1)
        ws.set_margins(left=0.4, right=0.4, top=0.5, bottom=0.5)
        _set_column_widths(ws, max_col)

        row = 0
        ws.merge_range(
            row,
            0,
            row,
            max_col,
            ctx.get("titulo_informe") or "Cartera por edades",
            fmts["title"],
        )
        row += 1
        ws.merge_range(
            row,
            0,
            row,
            max_col,
            f"Fecha de corte: {filtros.get('fecha_corte', '')}",
            fmts["subtitle"],
        )
        row += 1
        razon = str(empresa.get("razon_social") or "").strip()
        nit_txt = empresa.get("nit") or "N/A"
        fg = ctx.get("fecha_generacion")
        gen_txt = fg.strftime("%d/%m/%Y %H:%M") if fg else ""
        bloque_emp = f"{razon}\nNit: {nit_txt}\n{gen_txt}".strip() or "—"
        ws.merge_range(row, 0, row, max_col, bloque_emp, fmts["empresa_meta"])
        row += 2

        # --- Filtros (misma rejilla semántica que el PDF) ---
        filas_kv = [
            ("Presentación", filtros.get("presentacion") or ""),
            ("Plazos", filtros.get("plazos") or ""),
            ("Cliente", filtros.get("tercero") or "Todos"),
            ("Bodega", filtros.get("bodega") or "Todas"),
            ("Tipo de tercero", filtros.get("tipo_tercero") or "Todos"),
            (
                "Días vencidos",
                (
                    str(filtros.get("dias_vencidos"))
                    if filtros.get("dias_vencidos") not in ("", None)
                    else "No aplica"
                ),
            ),
            ("Vendedores", filtros.get("vendedores") or "Todos"),
            (
                "Saldo mayor o igual a",
                (
                    formato_colombiano(filtros.get("saldo_mayor_a"), 2)
                    if filtros.get("saldo_mayor_a") not in ("", None)
                    else "No aplica"
                ),
            ),
        ]
        for i in range(0, len(filas_kv), 2):
            a, va = filas_kv[i]
            if i + 1 < len(filas_kv):
                b, vb = filas_kv[i + 1]
            else:
                b, vb = "", ""
            ws.write(row, 0, a, fmts["filtro_label"])
            ws.merge_range(row, 1, row, 3, str(va), fmts["filtro_valor"])
            ws.write(row, 4, b, fmts["filtro_label"])
            ws.merge_range(row, 5, row, max_col, str(vb), fmts["filtro_valor"])
            row += 1
        row += 1

        if ctx.get("sin_datos"):
            ws.merge_range(
                row,
                0,
                row,
                max_col,
                "No hay datos para los filtros seleccionados.",
                fmts["muted"],
            )
            row += 1
            workbook.close()
            output.seek(0)
            nombre = f"cartera_edades_{ctx.get('fecha_corte_archivo', 'export')}.xlsx"
            resp = HttpResponse(
                output.read(),
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            resp["Content-Disposition"] = f'attachment; filename="{nombre}"'
            return resp

        for idx, ter in enumerate(ctx["terceros"]):
            # Cabecera de tercero (misma estructura que cartera_edades.html: 2 filas)
            row += 1 if idx == 0 else 2
            ws.write(row, 0, "Nit", fmts["tercero_hdr"])
            ws.merge_range(row, 1, row, 2, str(ter.get("nit") or ""), fmts["td"])
            ws.write(row, 3, "Teléfono", fmts["tercero_hdr"])
            ws.merge_range(row, 4, row, 5, str(ter.get("telefono") or ""), fmts["td"])
            ws.write(row, 6, "Ciudad", fmts["tercero_hdr"])
            ws.merge_range(
                row, 7, row, max_col, str(ter.get("ciudad") or ""), fmts["td"]
            )
            row += 1
            ws.write(row, 0, "Cliente", fmts["tercero_hdr"])
            ws.merge_range(
                row, 1, row, 4, str(ter.get("descripcion") or ""), fmts["td"]
            )
            ws.write(row, 5, "Tipo", fmts["tercero_hdr"])
            ws.merge_range(
                row, 6, row, max_col, str(ter.get("tipo_tercero") or ""), fmts["td"]
            )
            row += 1

            headers = [
                "Prefijo",
                "Número",
                "Fecha",
                "Vence",
                "Valor",
                "Saldo",
                "Dias venc",
                "Vencido",
                "A vencer",
            ]
            for c, h in enumerate(headers):
                fmt = fmts["th_right"] if c >= 4 else fmts["th"]
                ws.write(row, c, h, fmt)
            row += 1

            for inv in ter.get("facturas") or []:
                ws.write(row, 0, str(inv.get("prefijo") or ""), fmts["td"])
                ws.write(
                    row,
                    1,
                    str(inv.get("numero") if inv.get("numero") is not None else ""),
                    fmts["td_right"],
                )
                ws.write(row, 2, _fmt_date(inv.get("fecha")), fmts["td_center"])
                ws.write(
                    row, 3, _fmt_date(inv.get("fecha_vencimiento")), fmts["td_center"]
                )
                ws.write_number(row, 4, float(inv.get("valor") or 0), fmts["num"])
                ws.write_number(row, 5, float(inv.get("saldo") or 0), fmts["num"])
                ws.write(row, 6, str(inv.get("plazo") or ""), fmts["td_center"])
                ws.write_number(
                    row, 7, float(inv.get("valor_vencido") or 0), fmts["num"]
                )
                ws.write_number(row, 8, float(inv.get("a_vencer") or 0), fmts["num"])
                row += 1

            ws.merge_range(row, 0, row, 3, "Total tercero", fmts["total_label"])
            ws.write_number(
                row, 4, float(ter.get("total_valor") or 0), fmts["total_row"]
            )
            ws.write_number(
                row, 5, float(ter.get("total_saldo") or 0), fmts["total_row"]
            )
            ws.write(row, 6, "", fmts["total_row"])
            ws.write_number(
                row, 7, float(ter.get("total_vencido") or 0), fmts["total_row"]
            )
            ws.write_number(
                row, 8, float(ter.get("total_a_vencer") or 0), fmts["total_row"]
            )
            row += 1

            if bucket_labels:
                row += 1
                ws.write(row, 0, "Vencidos por plazo", fmts["th"])
                for j, lab in enumerate(bucket_labels):
                    ws.write(row, 1 + j, lab, fmts["th_right"])
                row += 1
                ws.write(row, 0, "Total vencido tercero", fmts["filtro_label"])
                tb = ter.get("total_buckets") or []
                for j in range(len(bucket_labels)):
                    val = float(tb[j]) if j < len(tb) else 0.0
                    ws.write_number(row, 1 + j, val, fmts["num"])
                row += 1

        # --- Total general ---
        row += 2
        ws.merge_range(row, 0, row, 2, "Total general", fmts["section_hdr"])
        row += 1
        ws.write(row, 0, "Concepto", fmts["th"])
        ws.write(row, 1, "Valor", fmts["th_right"])
        ws.write(row, 2, "% / saldo", fmts["th_right"])
        row += 1
        saldo_g = ctx.get("total_general_saldo") or 0
        try:
            saldo_gf = float(saldo_g)
        except (TypeError, ValueError):
            saldo_gf = 0.0
        pct_v = ctx.get("pct_vencido_sobre_saldo")
        pct_a = ctx.get("pct_a_vencer_sobre_saldo")
        try:
            pv = float(pct_v) if pct_v is not None else 0.0
        except (TypeError, ValueError):
            pv = 0.0
        try:
            pa = float(pct_a) if pct_a is not None else 0.0
        except (TypeError, ValueError):
            pa = 0.0
        ws.write(row, 0, "Valor", fmts["td"])
        ws.write_number(row, 1, float(ctx.get("total_general_valor") or 0), fmts["num"])
        ws.write(row, 2, "—", fmts["td_center"])
        row += 1
        ws.write(row, 0, "Saldo", fmts["td"])
        ws.write_number(row, 1, saldo_gf, fmts["num"])
        ws.write(row, 2, "100,00%" if saldo_gf > 0 else "—", fmts["td_center"])
        row += 1
        ws.write(row, 0, "Vencido", fmts["td"])
        ws.write_number(
            row, 1, float(ctx.get("total_general_vencido") or 0), fmts["num"]
        )
        ws.write(row, 2, f"{pv:.2f}%", fmts["td_center"])
        row += 1
        ws.write(row, 0, "A vencer", fmts["td"])
        ws.write_number(
            row, 1, float(ctx.get("total_general_a_vencer") or 0), fmts["num"]
        )
        ws.write(row, 2, f"{pa:.2f}%", fmts["td_center"])
        row += 1

        if bucket_labels:
            row += 1
            ws.merge_range(
                row,
                0,
                row,
                len(bucket_labels),
                "Vencidos por plazo (total general)",
                fmts["section_hdr"],
            )
            row += 1
            ws.write(row, 0, "Tercero / plazo", fmts["th"])
            for j, lab in enumerate(bucket_labels):
                ws.write(row, 1 + j, lab, fmts["th_right"])
            row += 1
            for ter in ctx["terceros"]:
                ws.write(row, 0, str(ter.get("descripcion") or ""), fmts["td"])
                tb = ter.get("total_buckets") or []
                for j in range(len(bucket_labels)):
                    val = float(tb[j]) if j < len(tb) else 0.0
                    ws.write_number(row, 1 + j, val, fmts["num"])
                row += 1
            ws.write(row, 0, "Total vencido (informe)", fmts["total_label"])
            tgb = ctx.get("total_general_buckets") or []
            for j in range(len(bucket_labels)):
                val = float(tgb[j]) if j < len(tgb) else 0.0
                ws.write_number(row, 1 + j, val, fmts["total_row"])
            row += 1

        workbook.close()
        output.seek(0)
        nombre = f"cartera_edades_{ctx.get('fecha_corte_archivo', 'export')}.xlsx"
        resp = HttpResponse(
            output.read(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = f'attachment; filename="{nombre}"'
        logger.info("Excel cartera por edades generado: %s", nombre)
        return resp
