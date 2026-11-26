"""Export Excel — informe saldos por fecha (contabilidad).

Las celdas numéricas usan formatos xlsxwriter; los textos de encabezado de grupo
muestran importes con ``formato_colombiano`` (p. ej. saldo anterior).
"""

from __future__ import annotations

import logging
from io import BytesIO
from typing import Any, Dict

import xlsxwriter
from django.http import HttpResponse

from ewoa.contabilidad.services.saldos_fecha_constants import PresentacionSaldosFecha
from ewoa.contabilidad.services.saldos_fecha_cuenta_service import (
    SaldosFechaCuentaService,
)
from ewoa.cxc.utils.informe_cxc_excel_formats import (
    ANCHO_CXC_DESCRIPCION,
    ANCHO_CXC_FECHA,
    ANCHO_CXC_MONEDA,
    crear_formatos_informe_cxc,
)
from ewoa.utils.formatters import formato_colombiano

logger = logging.getLogger(__name__)


def _float_dec(val: Any) -> float:
    """Convierte un importe a float para celdas numéricas de Excel."""
    if val is None:
        return 0.0
    try:
        return float(val)
    except (TypeError, ValueError):
        return 0.0


class SaldosFechaExcelService:
    """Genera el archivo Excel del informe saldos por fecha."""

    @classmethod
    def export_excel(cls, request) -> HttpResponse:
        """Construye el libro Excel según la presentación del informe."""
        bundle = SaldosFechaCuentaService.build_excel_bundle(request)
        ctx: Dict[str, Any] = bundle["ctx"]
        nombre = bundle["filename"]
        presentacion = ctx.get("presentacion") or PresentacionSaldosFecha.CUENTA

        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        fmts = crear_formatos_informe_cxc(workbook)
        ws = workbook.add_worksheet("Saldos por fecha"[:31])
        ws.set_paper(1)
        ws.set_margins(left=0.4, right=0.4, top=0.5, bottom=0.5)

        max_col = cls._max_col(presentacion)
        cls._set_column_widths(ws, presentacion, max_col)

        row = cls._write_header(ws, fmts, ctx, max_col)
        row = cls._write_filtros(ws, fmts, ctx, row, max_col)
        row += 1

        if presentacion == PresentacionSaldosFecha.CUENTA:
            cls._write_cu(ws, fmts, ctx, row, max_col)
        elif presentacion == PresentacionSaldosFecha.CUENTA_TIPO:
            cls._write_cu_ti(ws, fmts, ctx, row, max_col)
        else:
            cls._write_cu_do(ws, fmts, ctx, row, max_col)

        workbook.close()
        output.seek(0)
        resp = HttpResponse(
            output.read(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = f'attachment; filename="{nombre}"'
        logger.info("Excel saldos por fecha generado: %s", nombre)
        return resp

    @staticmethod
    def _max_col(presentacion: str) -> int:
        if presentacion == PresentacionSaldosFecha.CUENTA:
            return 5
        if presentacion == PresentacionSaldosFecha.CUENTA_TIPO:
            return 6
        return 10

    @classmethod
    def _set_column_widths(cls, ws, presentacion: str, max_col: int) -> None:
        if presentacion == PresentacionSaldosFecha.CUENTA:
            widths = [14, ANCHO_CXC_DESCRIPCION, ANCHO_CXC_MONEDA] * 2 + [
                ANCHO_CXC_MONEDA
            ]
        elif presentacion == PresentacionSaldosFecha.CUENTA_TIPO:
            widths = [
                14,
                ANCHO_CXC_DESCRIPCION,
                ANCHO_CXC_MONEDA,
                12,
                ANCHO_CXC_DESCRIPCION,
                ANCHO_CXC_MONEDA,
                ANCHO_CXC_MONEDA,
            ]
        else:
            widths = [
                14,
                ANCHO_CXC_DESCRIPCION,
                ANCHO_CXC_MONEDA,
                ANCHO_CXC_FECHA,
                10,
                10,
                12,
                ANCHO_CXC_DESCRIPCION,
                ANCHO_CXC_DESCRIPCION,
                ANCHO_CXC_MONEDA,
                ANCHO_CXC_MONEDA,
                ANCHO_CXC_MONEDA,
            ]
        for c in range(max_col + 1):
            ws.set_column(c, c, widths[c] if c < len(widths) else 14)

    @classmethod
    def _write_header(cls, ws, fmts, ctx, max_col: int) -> int:
        empresa = ctx.get("empresa") or {}
        row = 0
        ws.merge_range(
            row,
            0,
            row,
            max_col,
            str(ctx.get("titulo_informe") or "Saldos por fecha"),
            fmts["title"],
        )
        row += 1
        subtitulo = str(ctx.get("subtitulo_informe") or "").strip()
        if subtitulo:
            ws.merge_range(row, 0, row, max_col, subtitulo, fmts["subtitle"])
            row += 1
        razon = str(empresa.get("razon_social") or "").strip()
        nit_txt = empresa.get("nit") or "N/A"
        fg = ctx.get("fecha_generacion")
        gen_txt = fg.strftime("%d/%m/%Y %H:%M") if fg else ""
        bloque = f"{razon}\nNit: {nit_txt}\n{gen_txt}".strip() or "—"
        ws.merge_range(row, 0, row, max_col, bloque, fmts["empresa_meta"])
        row += 2
        return row

    @classmethod
    def _write_filtros(cls, ws, fmts, ctx, row: int, max_col: int) -> int:
        for l1, v1, l2, v2 in ctx.get("filtros_filas") or []:
            if l1:
                ws.write(row, 0, l1, fmts["filtro_label"])
                ws.merge_range(row, 1, row, 2, v1, fmts["filtro_valor"])
            if l2:
                ws.write(row, 3, l2, fmts["filtro_label"])
                ws.merge_range(row, 4, row, max_col, v2, fmts["filtro_valor"])
            row += 1
        return row

    @classmethod
    def _write_cu(cls, ws, fmts, ctx, start_row: int, max_col: int) -> None:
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
            "Cuenta",
            "Descripción",
            "Saldo anterior",
            "Débitos",
            "Créditos",
            "Saldo final",
        ]
        for c, h in enumerate(heads):
            fmt = fmts["th_right"] if c >= 2 else fmts["th"]
            ws.write(row, c, h, fmt)
        row += 1
        for fila in ctx.get("filas") or []:
            ws.write(row, 0, str(fila.get("cuenta_contable") or ""), fmts["td"])
            ws.write(row, 1, str(fila.get("descripcion_cuenta") or ""), fmts["td"])
            ws.write_number(row, 2, _float_dec(fila.get("saldo_anterior")), fmts["num"])
            ws.write_number(row, 3, _float_dec(fila.get("debitos")), fmts["num"])
            ws.write_number(row, 4, _float_dec(fila.get("creditos")), fmts["num"])
            ws.write_number(row, 5, _float_dec(fila.get("saldo_final")), fmts["num"])
            row += 1
        tot = ctx.get("totales") or {}
        ws.write(row, 0, "Total general", fmts["total_label"])
        ws.merge_range(row, 1, row, 1, "", fmts["total_label"])
        for c, key in enumerate(
            ["saldo_anterior", "debitos", "creditos", "saldo_final"], start=2
        ):
            ws.write_number(row, c, _float_dec(tot.get(key)), fmts["total_row"])

    @classmethod
    def _write_cu_ti(cls, ws, fmts, ctx, start_row: int, max_col: int) -> None:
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
        for grupo in ctx.get("grupos") or []:
            hdr = (
                f"{grupo.get('cuenta_contable')} — {grupo.get('descripcion_cuenta')} | "
                f"Saldo ant.: {formato_colombiano(grupo.get('saldo_anterior'))}"
            )
            ws.merge_range(row, 0, row, max_col, hdr, fmts["tercero_hdr"])
            row += 1
            for c, h in enumerate(
                ["Tipo", "Descripción", "Débitos", "Créditos", "Saldo final"]
            ):
                fmt = fmts["th_right"] if c >= 2 else fmts["th"]
                ws.write(row, c + 1, h, fmt)
            row += 1
            for tipo in grupo.get("tipos") or []:
                ws.write(row, 1, str(tipo.get("tipo_codigo") or ""), fmts["td"])
                ws.write(row, 2, str(tipo.get("tipo_descripcion") or ""), fmts["td"])
                ws.write_number(row, 3, _float_dec(tipo.get("debitos")), fmts["num"])
                ws.write_number(row, 4, _float_dec(tipo.get("creditos")), fmts["num"])
                ws.write(row, 5, "—", fmts["td_center"])
                row += 1
            ws.write(row, 2, "Totales cuenta", fmts["total_label"])
            ws.write_number(
                row, 3, _float_dec(grupo.get("total_debitos")), fmts["total_row"]
            )
            ws.write_number(
                row, 4, _float_dec(grupo.get("total_creditos")), fmts["total_row"]
            )
            ws.write_number(
                row, 5, _float_dec(grupo.get("saldo_final")), fmts["total_row"]
            )
            row += 2
        tot = ctx.get("totales") or {}
        ws.write(row, 2, "Total general", fmts["total_label"])
        ws.write_number(row, 3, _float_dec(tot.get("debitos")), fmts["total_row"])
        ws.write_number(row, 4, _float_dec(tot.get("creditos")), fmts["total_row"])
        ws.write(row, 5, "—", fmts["td_center"])

    @classmethod
    def _write_cu_do(cls, ws, fmts, ctx, start_row: int, max_col: int) -> None:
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
            "Fecha",
            "Tipo",
            "Prefijo",
            "Número",
            "Tercero",
            "Observación",
            "Débitos",
            "Créditos",
            "Saldo final",
        ]
        for grupo in ctx.get("grupos") or []:
            hdr = (
                f"{grupo.get('cuenta_contable')} — {grupo.get('descripcion_cuenta')} | "
                f"Saldo ant.: {formato_colombiano(grupo.get('saldo_anterior'))}"
            )
            ws.merge_range(row, 0, row, max_col, hdr, fmts["tercero_hdr"])
            row += 1
            for c, h in enumerate(heads):
                col = c + 1
                fmt = fmts["th_right"] if h in ("Débitos", "Créditos") else fmts["th"]
                ws.write(row, col, h, fmt)
            row += 1
            for doc in grupo.get("documentos") or []:
                ws.write(row, 1, str(doc.get("fecha_display") or ""), fmts["td_center"])
                ws.write(row, 2, str(doc.get("tipo_codigo") or ""), fmts["td"])
                ws.write(row, 3, str(doc.get("prefijo") or ""), fmts["td"])
                ws.write(row, 4, str(doc.get("numero") or ""), fmts["td"])
                ws.write(row, 5, str(doc.get("tercero_descripcion") or ""), fmts["td"])
                ws.write(row, 6, str(doc.get("observacion") or ""), fmts["td"])
                ws.write_number(row, 7, _float_dec(doc.get("debitos")), fmts["num"])
                ws.write_number(row, 8, _float_dec(doc.get("creditos")), fmts["num"])
                ws.write(row, 9, "—", fmts["td_center"])
                row += 1
            ws.write(row, 6, "Totales cuenta", fmts["total_label"])
            ws.write_number(
                row, 7, _float_dec(grupo.get("total_debitos")), fmts["total_row"]
            )
            ws.write_number(
                row, 8, _float_dec(grupo.get("total_creditos")), fmts["total_row"]
            )
            ws.write_number(
                row, 9, _float_dec(grupo.get("saldo_final")), fmts["total_row"]
            )
            row += 2
        tot = ctx.get("totales") or {}
        ws.write(row, 6, "Total general", fmts["total_label"])
        ws.write_number(row, 7, _float_dec(tot.get("debitos")), fmts["total_row"])
        ws.write_number(row, 8, _float_dec(tot.get("creditos")), fmts["total_row"])
        ws.write(row, 9, "—", fmts["td_center"])
