"""
Export Excel — Listado de comprobantes de egreso CxP (misma URL que el PDF).

Misma fuente de datos que el PDF (`ListadoComprobanteEgresoCxpService.build_informe_bundle`).
Parámetro: ``excel=true``.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List

import xlsxwriter
from django.http import HttpResponse

from ewoa.cxc.utils.informe_cxc_excel_formats import (
    ANCHO_CXC_DESCRIPCION,
    ANCHO_CXC_FECHA,
    ANCHO_CXC_MONEDA_XL,
    ANCHO_CXC_PREFIJO,
    crear_formatos_informe_cxc,
)
from ewoa.cxp.services.listado_comprobante_egreso_cxp_service import (
    ListadoComprobanteEgresoCxpService,
)

logger = logging.getLogger(__name__)

_MERGE_REL = 8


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


class ListadoComprobanteEgresoCxpExcelService:
    """Excel del listado (relación, pagos, total por tercero)."""

    @classmethod
    def export_excel(cls, request) -> HttpResponse:
        bundle = ListadoComprobanteEgresoCxpService.build_informe_bundle(request)
        ctx: Dict[str, Any] = bundle["ctx"]
        presentacion: str = bundle["presentacion"]
        nombre = _xlsx_filename(bundle["filename_pdf"])

        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        fmts = crear_formatos_informe_cxc(workbook)

        sheet_names = {
            "relacion": "Comp. relación",
            "pagos": "Comp. pagos",
            "total-tercero": "Comp. tot tercero",
        }
        ws = workbook.add_worksheet(sheet_names.get(presentacion, "Listado")[:31])
        ws.set_paper(1)
        ws.set_margins(left=0.4, right=0.4, top=0.5, bottom=0.5)

        if presentacion == "relacion":
            cls._set_widths_relacion(ws)
            merge_col = _MERGE_REL
        elif presentacion == "pagos":
            cls._set_widths_pagos(ws)
            merge_col = 5
        else:
            ws.set_column(0, 0, 48)
            ws.set_column(1, 1, ANCHO_CXC_MONEDA_XL)
            merge_col = 1

        row = cls._write_header(ws, fmts, ctx, merge_col)
        row = cls._write_filtros(ws, fmts, ctx, merge_col, row)
        row += 1

        if ctx.get("sin_datos"):
            ws.merge_range(
                row,
                0,
                row,
                merge_col,
                "No hay datos para los filtros seleccionados.",
                fmts["muted"],
            )
        elif presentacion == "relacion":
            cls._body_relacion(ws, fmts, ctx, merge_col, row)
        elif presentacion == "pagos":
            cls._body_pagos(ws, fmts, ctx, merge_col, row)
        else:
            cls._body_total_tercero(ws, fmts, ctx, row)

        workbook.close()
        output.seek(0)
        resp = HttpResponse(
            output.read(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = f'attachment; filename="{nombre}"'
        logger.info(
            "Excel listado comprobantes CxP generado: %s (%s)", nombre, presentacion
        )
        return resp

    @staticmethod
    def _set_widths_relacion(ws) -> None:
        w = {
            0: ANCHO_CXC_PREFIJO,
            1: 12,
            2: ANCHO_CXC_FECHA,
            3: 14,
            4: 32,
            5: ANCHO_CXC_MONEDA_XL,
            6: ANCHO_CXC_DESCRIPCION,
            7: 18,
            8: 10,
        }
        for c in range(0, 9):
            ws.set_column(c, c, w.get(c, 18))

    @staticmethod
    def _set_widths_pagos(ws) -> None:
        for c, width in enumerate(
            [
                12,
                12,
                ANCHO_CXC_MONEDA_XL,
                ANCHO_CXC_MONEDA_XL,
                ANCHO_CXC_MONEDA_XL,
                ANCHO_CXC_MONEDA_XL,
            ]
        ):
            ws.set_column(c, c, width)

    @classmethod
    def _write_header(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], max_col: int
    ) -> int:
        empresa = ctx.get("empresa") or {}
        row = 0
        ws.merge_range(
            row,
            0,
            row,
            max_col,
            str(ctx.get("titulo_informe") or "Listado de comprobantes"),
            fmts["title"],
        )
        row += 1
        filtros = ctx.get("filtros") or {}
        ws.merge_range(
            row,
            0,
            row,
            max_col,
            f"{filtros.get('fecha_inicial', '')} — {filtros.get('fecha_final', '')}",
            fmts["subtitle"],
        )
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
    def _write_filtros(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], max_col: int, row: int
    ) -> int:
        filtros = ctx.get("filtros") or {}
        filas: List[tuple[str, str]] = [
            ("Tipos", str(filtros.get("tipos_documento") or "")),
            (
                "Rango fechas",
                f"{filtros.get('fecha_inicial', '')} al {filtros.get('fecha_final', '')}",
            ),
            ("Estado", str(filtros.get("estado") or "")),
        ]
        if filtros.get("prefijo"):
            filas.append(("Prefijo", str(filtros["prefijo"])))
        if filtros.get("tercero"):
            filas.append(("Tercero", str(filtros["tercero"])))
        for label, valor in filas:
            ws.write(row, 0, label, fmts["filtro_label"])
            ws.merge_range(row, 1, row, max_col, valor, fmts["filtro_valor"])
            row += 1
        return row

    @classmethod
    def _body_relacion(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], max_col: int, row: int
    ) -> None:
        heads = [
            "Prefijo",
            "Número",
            "Fecha",
            "Nit tercero",
            "Tercero",
            "Valor pagado",
            "Cuentas bancarias",
            "Tipo",
            "Anulado",
        ]
        for c, h in enumerate(heads):
            fmt = fmts["th_right"] if c == 5 else fmts["th"]
            ws.write(row, c, h, fmt)
        row += 1
        for fl in ctx.get("filas") or []:
            ws.write(row, 0, str(fl.get("prefijo") or ""), fmts["td"])
            ws.write_number(row, 1, int(fl.get("numero") or 0), fmts["td_right"])
            ws.write(row, 2, _fmt_date(fl.get("fecha")), fmts["td_center"])
            ws.write(row, 3, str(fl.get("tercero_nit") or ""), fmts["td"])
            ws.write(row, 4, str(fl.get("tercero_desc") or ""), fmts["td"])
            ws.write_number(row, 5, _float_dec(fl.get("valor_pagado")), fmts["num"])
            ws.write(row, 6, str(fl.get("cuentas") or ""), fmts["td"])
            ws.write(row, 7, str(fl.get("tipo") or ""), fmts["td"])
            ws.write(row, 8, str(fl.get("anulado") or ""), fmts["td_center"])
            row += 1
        ws.merge_range(row, 0, row, 4, "Total", fmts["total_label"])
        ws.write_number(
            row, 5, _float_dec(ctx.get("total_valor_pagado")), fmts["total_row"]
        )
        ws.merge_range(row, 6, row, max_col, "", fmts["total_row"])

    @classmethod
    def _body_total_tercero(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], row: int
    ) -> None:
        ws.write(row, 0, "Tercero", fmts["th"])
        ws.write(row, 1, "Valor pagado", fmts["th_right"])
        row += 1
        for fl in ctx.get("filas") or []:
            nit = str(fl.get("tercero_nit") or "")
            desc = str(fl.get("tercero_desc") or "")
            tercero_txt = " — ".join(x for x in (nit, desc) if x)
            ws.write(row, 0, tercero_txt, fmts["td"])
            ws.write_number(row, 1, _float_dec(fl.get("valor_pagado")), fmts["num"])
            row += 1
        ws.write(row, 0, "Total general", fmts["total_label"])
        ws.write_number(
            row, 1, _float_dec(ctx.get("total_valor_pagado")), fmts["total_row"]
        )

    @classmethod
    def _body_pagos(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], max_col: int, row: int
    ) -> None:
        for fl in ctx.get("filas") or []:
            pref = str(fl.get("prefijo") or "")
            num = fl.get("numero")
            fecha_txt = _fmt_date(fl.get("fecha"))
            nit = str(fl.get("tercero_nit") or "")
            desc = str(fl.get("tercero_desc") or "")
            vp = _float_dec(fl.get("valor_pagado"))
            hdr = (
                f"{pref}-{num} | {fecha_txt} | {nit} — {desc} | "
                f"Tipo: {fl.get('tipo') or ''} | Anulado: {fl.get('anulado') or ''} | "
                f"Valor pagado: {vp} | "
                f"Cuentas: {fl.get('cuentas') or ''}"
            )
            ws.merge_range(row, 0, row, max_col, hdr, fmts["tercero_hdr"])
            row += 1
            heads = [
                "Prefijo",
                "Número",
                "Valor pagado",
                "Descuento",
                "Retefuente",
                "Reteica",
            ]
            for c, h in enumerate(heads):
                fmt = fmts["th_right"] if c >= 2 else fmts["th"]
                ws.write(row, c, h, fmt)
            row += 1
            obligaciones = list(fl.get("obligaciones") or [])
            if not obligaciones:
                ws.merge_range(
                    row, 0, row, max_col, "Sin obligaciones pagadas.", fmts["muted"]
                )
                row += 1
            else:
                for o in obligaciones:
                    ws.write(row, 0, str(o.get("prefijo") or ""), fmts["td"])
                    ws.write(
                        row,
                        1,
                        str(o.get("numero") if o.get("numero") is not None else ""),
                        fmts["td"],
                    )
                    ws.write_number(
                        row, 2, _float_dec(o.get("valor_pagado")), fmts["num"]
                    )
                    ws.write_number(row, 3, _float_dec(o.get("descuento")), fmts["num"])
                    ws.write_number(
                        row, 4, _float_dec(o.get("retefuente")), fmts["num"]
                    )
                    ws.write_number(row, 5, _float_dec(o.get("reteica")), fmts["num"])
                    row += 1
            row += 1

        ws.merge_range(row, 0, row, max_col, "Total general", fmts["section_hdr"])
        row += 1
        ws.write(row, 0, "Valor pagado", fmts["filtro_label"])
        ws.write(row, 1, "Descuento", fmts["filtro_label"])
        ws.write(row, 2, "Retefuente", fmts["filtro_label"])
        ws.write(row, 3, "Reteica", fmts["filtro_label"])
        row += 1
        ws.write_number(row, 0, _float_dec(ctx.get("total_valor_pagado")), fmts["num"])
        ws.write_number(row, 1, _float_dec(ctx.get("total_descuento")), fmts["num"])
        ws.write_number(row, 2, _float_dec(ctx.get("total_retefuente")), fmts["num"])
        ws.write_number(row, 3, _float_dec(ctx.get("total_reteica")), fmts["num"])
