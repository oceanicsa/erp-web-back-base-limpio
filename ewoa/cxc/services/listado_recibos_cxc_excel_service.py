"""
Export Excel — Listado de recibos CxC (misma URL que el PDF).

Misma fuente de datos que el PDF (`ListadoRecibosCxcService.build_informe_bundle`).
Parámetro: ``excel=true`` (mismos query params que el PDF, incl. ``presentacion``).
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List

import xlsxwriter
from django.http import HttpResponse

from ewoa.cxc.services.listado_recibos_cxc_service import ListadoRecibosCxcService
from ewoa.cxc.utils.informe_cxc_excel_formats import (
    ANCHO_CXC_DESCRIPCION,
    ANCHO_CXC_FECHA,
    ANCHO_CXC_MONEDA_XL,
    ANCHO_CXC_PREFIJO,
    crear_formatos_informe_cxc,
)

logger = logging.getLogger(__name__)

_MERGE_COL = 8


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


class ListadoRecibosCxcExcelService:
    """Excel del listado de recibos (relación, pagos, total por tercero)."""

    @classmethod
    def export_excel(cls, request) -> HttpResponse:
        bundle = ListadoRecibosCxcService.build_informe_bundle(request)
        ctx: Dict[str, Any] = bundle["ctx"]
        presentacion: str = bundle["presentacion"]
        nombre = _xlsx_filename(bundle["filename_pdf"])

        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        fmts = crear_formatos_informe_cxc(workbook)

        sheet_names = {
            "relacion": "Recibos relación",
            "pagos": "Recibos pagos",
            "total-tercero": "Recibos tot tercero",
        }
        ws = workbook.add_worksheet(sheet_names.get(presentacion, "Listado")[:31])
        ws.set_paper(1)
        ws.set_margins(left=0.4, right=0.4, top=0.5, bottom=0.5)

        if presentacion == "relacion":
            cls._set_widths_relacion(ws)
        elif presentacion == "pagos":
            cls._set_widths_pagos(ws)
        else:
            cls._set_widths_total_tercero(ws)

        row = cls._write_header(ws, fmts, ctx)
        row = cls._write_filtros_listado(ws, fmts, ctx, row)
        row += 1

        if ctx.get("sin_datos"):
            ws.merge_range(
                row,
                0,
                row,
                _MERGE_COL,
                "No hay datos para los filtros seleccionados.",
                fmts["muted"],
            )
        elif presentacion == "relacion":
            cls._body_relacion(ws, fmts, ctx, row)
        elif presentacion == "pagos":
            cls._body_pagos(ws, fmts, ctx, row)
        else:
            cls._body_total_tercero(ws, fmts, ctx, row)

        workbook.close()
        output.seek(0)
        resp = HttpResponse(
            output.read(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = f'attachment; filename="{nombre}"'
        logger.info("Excel listado recibos CxC generado: %s (%s)", nombre, presentacion)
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
            7: 16,
            8: 10,
        }
        for c in range(0, 9):
            ws.set_column(c, c, w.get(c, 18))

    @staticmethod
    def _set_widths_pagos(ws) -> None:
        for c, width in enumerate(
            [
                ANCHO_CXC_FECHA,
                14,
                36,
                ANCHO_CXC_MONEDA_XL,
                ANCHO_CXC_MONEDA_XL,
                ANCHO_CXC_MONEDA_XL,
                ANCHO_CXC_MONEDA_XL,
                ANCHO_CXC_MONEDA_XL,
                ANCHO_CXC_MONEDA_XL,
            ]
        ):
            ws.set_column(c, c, width)

    @staticmethod
    def _set_widths_total_tercero(ws) -> None:
        ws.set_column(0, 0, 48)
        ws.set_column(1, 1, ANCHO_CXC_MONEDA_XL)

    @classmethod
    def _write_header(cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any]) -> int:
        empresa = ctx.get("empresa") or {}
        row = 0
        ws.merge_range(
            row,
            0,
            row,
            _MERGE_COL,
            str(ctx.get("titulo_informe") or "Listado de recibos"),
            fmts["title"],
        )
        row += 1
        filtros = ctx.get("filtros") or {}
        ws.merge_range(
            row,
            0,
            row,
            _MERGE_COL,
            f"{filtros.get('fecha_inicial', '')} — {filtros.get('fecha_final', '')}",
            fmts["subtitle"],
        )
        row += 1
        razon = str(empresa.get("razon_social") or "").strip()
        nit_txt = empresa.get("nit") or "N/A"
        fg = ctx.get("fecha_generacion")
        gen_txt = fg.strftime("%d/%m/%Y %H:%M") if fg else ""
        bloque = f"{razon}\nNit: {nit_txt}\n{gen_txt}".strip() or "—"
        ws.merge_range(row, 0, row, _MERGE_COL, bloque, fmts["empresa_meta"])
        row += 2
        return row

    @classmethod
    def _write_filtros_listado(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], row: int
    ) -> int:
        """Misma rejilla semántica que el bloque de filtros del PDF (listado_recibos_*.html)."""
        filtros = ctx.get("filtros") or {}
        filas: List[tuple[str, str]] = [
            ("Tipos documento", str(filtros.get("tipos_documento") or "")),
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
        if filtros.get("vendedores"):
            filas.append(("Vendedores", str(filtros["vendedores"])))
        for label, valor in filas:
            ws.write(row, 0, label, fmts["filtro_label"])
            ws.merge_range(row, 1, row, _MERGE_COL, valor, fmts["filtro_valor"])
            row += 1
        return row

    @classmethod
    def _body_relacion(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], row: int
    ) -> None:
        heads = [
            "Prefijo",
            "Número",
            "Fecha",
            "Nit tercero",
            "Tercero",
            "Valor recibido",
            "Cuentas",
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
            ws.write_number(row, 5, _float_dec(fl.get("valor_recibido")), fmts["num"])
            ws.write(row, 6, str(fl.get("cuentas") or ""), fmts["td"])
            ws.write(row, 7, str(fl.get("tipo_recibo") or ""), fmts["td"])
            ws.write(row, 8, str(fl.get("anulado") or ""), fmts["td_center"])
            row += 1
        ws.merge_range(row, 0, row, 4, "Total", fmts["total_label"])
        ws.write_number(
            row, 5, _float_dec(ctx.get("total_valor_recibido")), fmts["total_row"]
        )
        ws.merge_range(row, 6, row, 8, "", fmts["total_row"])

    @classmethod
    def _body_total_tercero(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], row: int
    ) -> None:
        ws.write(row, 0, "Tercero", fmts["th"])
        ws.write(row, 1, "Valor recibido", fmts["th_right"])
        row += 1
        for fl in ctx.get("filas") or []:
            nit = str(fl.get("tercero_nit") or "")
            desc = str(fl.get("tercero_desc") or "")
            tercero_txt = " — ".join(x for x in (nit, desc) if x)
            ws.write(row, 0, tercero_txt, fmts["td"])
            ws.write_number(row, 1, _float_dec(fl.get("valor_recibido")), fmts["num"])
            row += 1
        ws.write(row, 0, "Total general", fmts["total_label"])
        ws.write_number(
            row, 1, _float_dec(ctx.get("total_valor_recibido")), fmts["total_row"]
        )

    @classmethod
    def _body_pagos(
        cls, ws, fmts: Dict[str, Any], ctx: Dict[str, Any], row: int
    ) -> None:
        for forma in ctx.get("formas") or []:
            ws.merge_range(
                row,
                0,
                row,
                8,
                f"Cuentas bancarias: {forma.get('forma_pago') or ''}",
                fmts["section_hdr"],
            )
            row += 1
            for tipo in forma.get("tipos") or []:
                ws.merge_range(
                    row,
                    0,
                    row,
                    8,
                    f"Tipo de documento: {tipo.get('tipo_documento') or ''}",
                    fmts["tercero_hdr"],
                )
                row += 1
                heads = [
                    "Fecha",
                    "Número",
                    "Tercero",
                    "Valor recibido",
                    "Excedente",
                    "Valor pagado",
                    "Descuento",
                    "Retefuente",
                    "Reteica",
                ]
                for c, h in enumerate(heads):
                    fmt = fmts["th_right"] if c >= 3 else fmts["th"]
                    ws.write(row, c, h, fmt)
                row += 1
                for fila in tipo.get("filas") or []:
                    ws.write(row, 0, _fmt_date(fila.get("fecha")), fmts["td"])
                    num = str(fila.get("numero") or "")
                    if fila.get("anulado"):
                        num = f"{num} | Anulado"
                    ws.write(row, 1, num, fmts["td"])
                    ws.write(row, 2, str(fila.get("tercero") or ""), fmts["td"])
                    ws.write_number(
                        row, 3, _float_dec(fila.get("valor_recibido")), fmts["num"]
                    )
                    ws.write_number(
                        row, 4, _float_dec(fila.get("excedente")), fmts["num"]
                    )
                    ws.write_number(
                        row, 5, _float_dec(fila.get("valor_pagado")), fmts["num"]
                    )
                    ws.write_number(
                        row, 6, _float_dec(fila.get("descuento")), fmts["num"]
                    )
                    ws.write_number(
                        row, 7, _float_dec(fila.get("retefuente")), fmts["num"]
                    )
                    ws.write_number(
                        row, 8, _float_dec(fila.get("reteica")), fmts["num"]
                    )
                    row += 1
                if forma.get("mostrar_subtotal_tipo"):
                    ws.merge_range(
                        row,
                        0,
                        row,
                        3,
                        f"Subtotal {tipo.get('tipo_documento') or ''}",
                        fmts["total_label"],
                    )
                    ws.write_number(
                        row, 4, _float_dec(tipo.get("sub_excedente")), fmts["total_row"]
                    )
                    ws.write_number(
                        row, 5, _float_dec(tipo.get("sub_pagado")), fmts["total_row"]
                    )
                    ws.write_number(
                        row, 6, _float_dec(tipo.get("sub_descuento")), fmts["total_row"]
                    )
                    ws.write_number(
                        row,
                        7,
                        _float_dec(tipo.get("sub_retefuente")),
                        fmts["total_row"],
                    )
                    ws.write_number(
                        row, 8, _float_dec(tipo.get("sub_reteica")), fmts["total_row"]
                    )
                    row += 1
                row += 1

            ws.merge_range(
                row,
                0,
                row,
                8,
                f"Subtotal forma {forma.get('forma_pago') or ''}",
                fmts["section_hdr"],
            )
            row += 1
            for c, h in enumerate(
                [
                    "Valor recibido",
                    "Excedente",
                    "Valor pagado",
                    "Descuento",
                    "Retefuente",
                    "Reteica",
                ]
            ):
                ws.write(row, c + 3, h, fmts["th_right"])
            row += 1
            ws.write_number(
                row, 3, _float_dec(forma.get("sub_valor_recibido")), fmts["num"]
            )
            ws.write_number(row, 4, _float_dec(forma.get("sub_excedente")), fmts["num"])
            ws.write_number(row, 5, _float_dec(forma.get("sub_pagado")), fmts["num"])
            ws.write_number(row, 6, _float_dec(forma.get("sub_descuento")), fmts["num"])
            ws.write_number(
                row, 7, _float_dec(forma.get("sub_retefuente")), fmts["num"]
            )
            ws.write_number(row, 8, _float_dec(forma.get("sub_reteica")), fmts["num"])
            row += 2

        ws.merge_range(row, 0, row, 8, "Total general", fmts["section_hdr"])
        row += 1
        ws.merge_range(row, 0, row, 2, "Suma valor recibido (recibos)", fmts["td"])
        ws.write_number(row, 3, _float_dec(ctx.get("gran_valor_recibido")), fmts["num"])
        ws.write(row, 4, "Excedente", fmts["th_right"])
        ws.write_number(row, 5, _float_dec(ctx.get("gran_excedente")), fmts["num"])
        row += 1
        ws.merge_range(row, 0, row, 1, "Totales generales", fmts["td"])
        for c, h in enumerate(
            [
                "Valor recibido",
                "Excedente",
                "Valor pagado",
                "Descuento",
                "Retefuente",
                "Reteica",
            ]
        ):
            ws.write(row, c + 2, h, fmts["th_right"])
        row += 1
        ws.write_number(row, 2, _float_dec(ctx.get("gran_valor_recibido")), fmts["num"])
        ws.write_number(row, 3, _float_dec(ctx.get("gran_excedente")), fmts["num"])
        ws.write_number(row, 4, _float_dec(ctx.get("gran_pagado")), fmts["num"])
        ws.write_number(row, 5, _float_dec(ctx.get("gran_descuento")), fmts["num"])
        ws.write_number(row, 6, _float_dec(ctx.get("gran_retefuente")), fmts["num"])
        ws.write_number(row, 7, _float_dec(ctx.get("gran_reteica")), fmts["num"])
