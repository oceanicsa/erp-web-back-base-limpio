from __future__ import annotations

from io import BytesIO
from typing import Any, List, Tuple

import xlsxwriter
from xlsxwriter.utility import xl_col_to_name
from xlsxwriter.workbook import Workbook
from xlsxwriter.worksheet import Worksheet

from ewoa.core.utils.informe_tabla_alineacion import ALINEACION_CELDA_INFORME
from ewoa.informes_personalizables.catalogo import tabla_label
from ewoa.informes_personalizables.models import EstructuraInforme
from ewoa.informes_personalizables.services import informe_query_service


def _valor_celda(valor: Any, columna: dict) -> Any:
    if not columna.get("numeric") or valor in ("", None):
        return valor
    try:
        return float(str(valor).replace(",", ""))
    except (TypeError, ValueError):
        return valor


def _formato_columna(
    workbook: Workbook, columna: dict, bold: bool = False, bg: str | None = None
):
    props = {
        "border": 1,
        "align": ALINEACION_CELDA_INFORME,
    }
    if bold:
        props["bold"] = True
    if bg:
        props["bg_color"] = bg
        props["font_color"] = "#FFFFFF"
    if columna.get("numeric"):
        props["num_format"] = "#,##0.00"
    return workbook.add_format(props)


def _formatos_por_columnas(
    workbook: Workbook, columnas: List[dict], bold: bool = False, bg: str | None = None
):
    return [_formato_columna(workbook, c, bold=bold, bg=bg) for c in columnas]


def _escribir_datos(
    sheet: Worksheet,
    columnas: List[dict],
    filas: list,
    data_fmts: list,
    first_data_row: int,
) -> None:
    for row_idx, fila in enumerate(filas, start=first_data_row):
        for col, columna in enumerate(columnas):
            valor = _valor_celda(fila.get(columna["key"], ""), columna)
            sheet.write(row_idx, col, valor, data_fmts[col])


def _escribir_totales(
    sheet: Worksheet,
    columnas: List[dict],
    resultado: dict,
    total_fmts: list,
    first_data_row: int,
) -> None:
    total_row = first_data_row + len(resultado["filas"])
    label_index = resultado.get("totales_label_index", 0)
    sheet.write(total_row, label_index, "Totales", total_fmts[label_index])
    last_data_row = first_data_row + len(resultado["filas"]) - 1
    for col, columna in enumerate(columnas):
        if col == label_index:
            continue
        if columna.get("numeric") and resultado["filas"]:
            col_letter = xl_col_to_name(col)
            formula = (
                f"=SUM({col_letter}{first_data_row + 1}:"
                f"{col_letter}{last_data_row + 1})"
            )
            sheet.write_formula(total_row, col, formula, total_fmts[col])
        else:
            valor = resultado["totales"].get(columna["key"], "")
            sheet.write(total_row, col, valor, total_fmts[col])


def generar_excel_bytes(
    estructura: EstructuraInforme, filtros_override=None
) -> Tuple[bytes, str]:
    resultado = informe_query_service.ejecutar(
        estructura, filtros_override=filtros_override, para_export=True
    )
    output = BytesIO()
    workbook = xlsxwriter.Workbook(output, {"in_memory": True})
    sheet = workbook.add_worksheet("Informe")
    title_fmt = workbook.add_format({"bold": True, "font_size": 14})

    sheet.write(0, 0, estructura.nombre, title_fmt)
    sheet.write(1, 0, tabla_label(estructura.tabla_base))

    columnas = resultado["columnas"]
    header_fmts = _formatos_por_columnas(workbook, columnas, bold=True, bg="#1a3a5f")
    for col, columna in enumerate(columnas):
        sheet.write(3, col, columna["label"], header_fmts[col])
        sheet.set_column(col, col, 18)

    data_fmts = _formatos_por_columnas(workbook, columnas)
    first_data_row = 4
    _escribir_datos(sheet, columnas, resultado["filas"], data_fmts, first_data_row)

    if resultado["totales"]:
        total_fmts = _formatos_por_columnas(workbook, columnas, bold=True, bg="#1a3a5f")
        _escribir_totales(sheet, columnas, resultado, total_fmts, first_data_row)

    workbook.close()
    output.seek(0)
    return output.getvalue(), estructura.nombre
