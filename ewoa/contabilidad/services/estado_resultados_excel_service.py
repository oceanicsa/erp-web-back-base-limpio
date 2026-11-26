"""
Export Excel — Estado de resultados.

Misma fuente de datos que el PDF (`EstadoResultadosService.build_report_context`).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from io import BytesIO
from typing import Any

import xlsxwriter
from django.http import HttpResponse

from ewoa.contabilidad.services.informe_contable_saldos_service import (
    InformeSaldosParams,
)
from ewoa.core.constants.informe_chart_colors import (
    BALANCE_GENERAL_BAR_COLORS,
    ESTADO_RESULTADOS_BAR_COLORS,
    excel_column_chart_points,
)
from ewoa.cxc.utils.informe_cxc_excel_formats import crear_formatos_informe_cxc

_SHEET = "Estado resultados"
_MAX_COL = 5


class EstadoResultadosExcelService:
    """Genera Excel de estado de resultados a partir del contexto del PDF."""

    @classmethod
    def export_excel(cls, ctx: dict[str, Any]) -> HttpResponse:
        filtros = ctx["filtros"]
        empresa = ctx.get("empresa") or {}
        params: InformeSaldosParams = ctx["params"]
        grafica: dict[str, Decimal] = ctx.get("grafica") or {}
        utilidad: Decimal = ctx.get("utilidad") or Decimal("0")

        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        fmts = crear_formatos_informe_cxc(workbook)
        ws = workbook.add_worksheet(_SHEET[:31])
        ws.set_paper(1)
        ws.set_margins(left=0.4, right=0.4, top=0.5, bottom=0.5)
        ws.set_column(0, 0, 18)
        ws.set_column(1, 1, 42)
        ws.set_column(2, 2, 18)
        ws.set_column(3, _MAX_COL, 14)

        row = 0
        ws.merge_range(
            row,
            0,
            row,
            _MAX_COL,
            ctx.get("titulo_informe") or "Estado de resultados",
            fmts["title"],
        )
        row += 1
        ws.merge_range(
            row,
            0,
            row,
            _MAX_COL,
            f"Período {filtros.get('periodo_inicial', '')} — {filtros.get('periodo_final', '')}",
            fmts["subtitle"],
        )
        row += 1
        razon = str(empresa.get("razon_social") or "").strip()
        nit_txt = empresa.get("nit") or "N/A"
        fg = ctx.get("fecha_generacion")
        gen_txt = fg.strftime("%d/%m/%Y %H:%M") if isinstance(fg, datetime) else ""
        bloque_emp = f"{razon}\nNit: {nit_txt}\n{gen_txt}".strip() or "—"
        ws.merge_range(row, 0, row, _MAX_COL, bloque_emp, fmts["empresa_meta"])
        row += 2

        filas_kv = [
            ("Presentación", filtros.get("presentacion") or ""),
            ("Saldos terceros", filtros.get("saldos_terceros") or ""),
            ("Mostrar saldos cero", filtros.get("mostrar_saldos_cero") or ""),
        ]
        for i in range(0, len(filas_kv), 2):
            a, va = filas_kv[i]
            if i + 1 < len(filas_kv):
                b, vb = filas_kv[i + 1]
            else:
                b, vb = "", ""
            ws.write(row, 0, a, fmts["filtro_label"])
            ws.merge_range(row, 1, row, 2, str(va), fmts["filtro_valor"])
            ws.write(row, 3, b, fmts["filtro_label"])
            ws.merge_range(row, 4, row, _MAX_COL, str(vb), fmts["filtro_valor"])
            row += 1
        row += 1

        if ctx.get("sin_datos"):
            ws.merge_range(
                row,
                0,
                row,
                _MAX_COL,
                "No hay datos para los filtros seleccionados.",
                fmts["muted"],
            )
            workbook.close()
            output.seek(0)
            nombre = cls._nombre_archivo(params)
            resp = HttpResponse(
                output.read(),
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            resp["Content-Disposition"] = f'attachment; filename="{nombre}"'
            return resp

        headers = ["Cuenta", "Nombre", "Saldo final"]
        for c, h in enumerate(headers):
            fmt = fmts["th_right"] if c == 2 else fmts["th"]
            ws.write(row, c, h, fmt)
        row += 1

        for fila in ctx.get("filas_planas") or []:
            indent = " " * (int(fila.get("indent", 0)) * 2)
            cuenta = (
                fila.get("nit")
                if fila.get("es_tercero") and fila.get("nit")
                else fila.get("cuenta", "")
            )
            nombre = (
                fila.get("nit_descripcion")
                if fila.get("es_tercero")
                else fila.get("nombre_cuenta", "")
            )
            ws.write(row, 0, f"{indent}{cuenta}", fmts["td"])
            ws.write(row, 1, f"{indent}{nombre}", fmts["td"])
            ws.write_number(row, 2, float(fila.get("saldo_final") or 0), fmts["num"])
            row += 1

        row += 1
        ws.write(row, 0, "Utilidad", fmts["th"])
        ws.write_number(row, 2, float(utilidad), fmts["num"])
        row += 2

        ws.merge_range(
            row, 0, row, _MAX_COL, "Ingresos / Gastos / Costos", fmts["subtitle"]
        )
        row += 1
        chart_row = row
        ws.write(row, 0, "Concepto", fmts["th"])
        ws.write(row, 1, "Valor", fmts["th_right"])
        row += 1
        conceptos = [
            ("Ingresos", abs(grafica.get("ingresos", Decimal("0")))),
            ("Gastos", abs(grafica.get("gastos", Decimal("0")))),
            ("Costos de ventas", abs(grafica.get("costos_ventas", Decimal("0")))),
            (
                "Costos de producción",
                abs(grafica.get("costos_produccion", Decimal("0"))),
            ),
        ]
        inicio_datos = row
        for nombre, valor in conceptos:
            ws.write(row, 0, nombre, fmts["td"])
            ws.write_number(row, 1, float(valor), fmts["num"])
            row += 1

        chart = workbook.add_chart({"type": "column"})
        chart.add_series(
            {
                "name": "Estado de resultados",
                "categories": [_SHEET, inicio_datos, 0, row - 1, 0],
                "values": [_SHEET, inicio_datos, 1, row - 1, 1],
                "points": excel_column_chart_points(ESTADO_RESULTADOS_BAR_COLORS),
            }
        )
        chart.set_title({"name": "Ingresos / Gastos / Costos"})
        chart.set_legend({"none": True})
        ws.insert_chart(chart_row, 3, chart, {"x_scale": 1.1, "y_scale": 1.1})

        if ctx.get("incluir_firmas"):
            firmas = ctx.get("firmas") or {}
            row += 2
            for slug, etiqueta in (
                ("representante_legal", "Representante legal"),
                ("contador", "Contador"),
            ):
                datos = firmas.get(slug) or {}
                if datos.get("nombre"):
                    ws.write(row, 0, etiqueta, fmts["filtro_label"])
                    linea = datos.get("nombre", "")
                    if datos.get("identificacion"):
                        linea = f"{linea} — {datos['identificacion']}"
                    if datos.get("tarjeta_profesional"):
                        linea = f"{linea} — T.P. {datos['tarjeta_profesional']}"
                    ws.merge_range(row, 1, row, _MAX_COL, linea, fmts["filtro_valor"])
                    row += 1

        workbook.close()
        output.seek(0)
        nombre = cls._nombre_archivo(params)
        resp = HttpResponse(
            output.read(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = f'attachment; filename="{nombre}"'
        return resp

    @staticmethod
    def _nombre_archivo(params: InformeSaldosParams) -> str:
        return (
            f"estado_resultados_{params.presentacion}_"
            f"{params.periodo_inicial.anio}{params.periodo_inicial.mes:02d}_"
            f"{params.periodo_final.anio}{params.periodo_final.mes:02d}.xlsx"
        )
