"""Export Excel — Balance de prueba."""

from __future__ import annotations

import logging
from decimal import Decimal
from io import BytesIO

import xlsxwriter
from django.http import HttpResponse

from ewoa.contabilidad.services.balance_prueba_service import BalancePruebaService
from ewoa.cxc.utils.informe_cxc_excel_formats import (
    ANCHO_CXC_DESCRIPCION,
    ANCHO_CXC_MONEDA,
    crear_formatos_informe_cxc,
)

logger = logging.getLogger(__name__)

_SHEET = "Balance de prueba"


class BalancePruebaExcelService:
    @classmethod
    def export_excel(cls, request) -> HttpResponse:
        ctx = BalancePruebaService.build_report_context(request)
        filtros = ctx["filtros"]
        empresa = ctx["empresa"] or {}
        filas = ctx["filas"]
        totales = ctx["totales"]

        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        fmts = crear_formatos_informe_cxc(workbook)
        ws = workbook.add_worksheet(_SHEET[:31])
        ws.set_paper(1)

        max_col = 5
        row = 0
        ws.merge_range(
            row, 0, row, max_col, ctx.get("titulo_informe") or _SHEET, fmts["title"]
        )
        row += 1
        ws.merge_range(
            row, 0, row, max_col, empresa.get("razon_social", ""), fmts["empresa"]
        )
        row += 1
        ws.merge_range(
            row,
            0,
            row,
            max_col,
            f"Periodo {filtros['periodo_desde']} — {filtros['periodo_hasta']}",
            fmts["subtitle"],
        )
        row += 2

        headers = [
            "Cuenta",
            "Nombre cuenta",
            "Saldo anterior",
            "Débitos",
            "Créditos",
            "Saldo final",
        ]
        for col, h in enumerate(headers):
            fmt = fmts["th_right"] if col >= 2 else fmts["th"]
            ws.write(row, col, h, fmt)
        row += 1

        ws.set_column(0, 0, 14)
        ws.set_column(1, 1, ANCHO_CXC_DESCRIPCION)
        for c in range(2, 6):
            ws.set_column(c, c, ANCHO_CXC_MONEDA)

        for fila in filas:
            indent = "  " * fila.indent
            cuenta_txt = fila.cuenta if not fila.es_tercero else ""
            nombre = f"{indent}{fila.nombre_cuenta}"
            ws.write(row, 0, cuenta_txt, fmts["td"])
            ws.write(row, 1, nombre, fmts["td"])
            ws.write(row, 2, float(fila.saldo_anterior), fmts["num"])
            ws.write(row, 3, float(fila.debitos), fmts["num"])
            ws.write(row, 4, float(fila.creditos), fmts["num"])
            ws.write(row, 5, float(fila.saldo_final), fmts["num"])
            row += 1

        ws.write(row, 0, "", fmts["total_label"])
        ws.write(row, 1, "Totales", fmts["total_label"])
        ws.write(row, 2, float(totales["saldo_anterior"]), fmts["total_row"])
        ws.write(row, 3, float(totales["debitos"]), fmts["total_row"])
        ws.write(row, 4, float(totales["creditos"]), fmts["total_row"])
        ws.write(row, 5, float(totales["saldo_final"]), fmts["total_row"])
        row += 1

        diferencia = totales.get("diferencia_debitos_creditos", Decimal("0"))
        if diferencia != 0:
            ws.write(row, 1, "Diferencia débitos − créditos", fmts["total_label"])
            ws.write(row, 3, float(diferencia), fmts["total_row"])
            row += 1

        verificacion = ctx.get("verificacion_patrimonial")
        if verificacion:
            row += 1
            ws.merge_range(
                row,
                0,
                row,
                max_col,
                f"ESTADO PATRIMONIAL: {verificacion['estado']}",
                fmts["subtitle"],
            )
            row += 1
            ws.merge_range(
                row,
                0,
                row,
                max_col,
                (
                    "Verificación (Activos − Pasivos): "
                    f"{float(verificacion['verificacion_activo_menos_pasivo']):,.2f} vs "
                    "Patrimonio + Utilidad: "
                    f"{float(verificacion['patrimonio_mas_utilidad']):,.2f}"
                ),
                fmts["td"],
            )
            row += 1
            ws.merge_range(
                row,
                0,
                row,
                max_col,
                f"Utilidad del periodo: {float(verificacion['utilidad']):,.2f}",
                fmts["td"],
            )
            row += 1
            if not verificacion.get("cuadrado"):
                ws.merge_range(
                    row,
                    0,
                    row,
                    max_col,
                    (
                        "Diferencia a Conciliar: "
                        f"{float(verificacion['diferencia']):,.2f}"
                    ),
                    fmts["td"],
                )
            libros = verificacion.get("libros")
            if libros:
                row += 1
                ws.merge_range(
                    row,
                    0,
                    row,
                    max_col,
                    f"ESTADO DE LIBROS: {libros['estado']}",
                    fmts["subtitle"],
                )
                row += 1
                ws.merge_range(
                    row,
                    0,
                    row,
                    max_col,
                    (
                        "Diferencia débitos − créditos (periodo): "
                        f"{float(libros['diferencia_debitos_creditos']):,.2f}"
                    ),
                    fmts["td"],
                )
                if libros.get("cantidad_documentos_descuadrados", 0) > 0:
                    row += 1
                    ws.merge_range(
                        row,
                        0,
                        row,
                        max_col,
                        (
                            "Documentos descuadrados: "
                            f"{libros['cantidad_documentos_descuadrados']}"
                        ),
                        fmts["td"],
                    )

        workbook.close()
        output.seek(0)
        filename = (
            f"balance_prueba_{filtros['periodo_desde']}_{filtros['periodo_hasta']}.xlsx"
        )
        response = HttpResponse(
            output.read(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response
