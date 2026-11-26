"""Exportación Excel/PDF del resumen de marketing."""

from __future__ import annotations

from io import BytesIO

import xlsxwriter
from django.http import HttpResponse
from fpdf import FPDF

from ewoa.marketing.services.reporte_service import resumen_marketing


def _filas_resumen(datos: dict) -> list[tuple[str, str]]:
    return [
        ("Periodo", f"{datos['periodo_inicio']} — {datos['periodo_fin']}"),
        ("Envíos totales", str(datos["envios_total"])),
        ("Envíos exitosos", str(datos["envios_exitosos"])),
        ("Envíos fallidos", str(datos["envios_fallidos"])),
        ("Entregados", str(datos["envios_entregados"])),
        ("Con apertura", str(datos["envios_con_apertura"])),
        ("Con clic", str(datos["envios_con_clic"])),
        ("Excedentes de cupo", str(datos["envios_excedentes"])),
        ("Cupones emitidos", str(datos["cupones_emitidos"])),
        ("Cupones redimidos", str(datos["cupones_redimidos"])),
        ("Cupones vigentes", str(datos["cupones_vigentes"])),
        ("Tasa redención (%)", str(datos["tasa_redencion"])),
        ("Tasa entrega (%)", str(datos["tasa_entrega"])),
        ("Tasa apertura (%)", str(datos["tasa_apertura"])),
        ("Tasa clic (%)", str(datos["tasa_clic"])),
        ("Tasa conversión (%)", str(datos["tasa_conversion"])),
        (
            "ROI estimado (descuento valor fijo redimido)",
            str(datos["descuento_redimido_valor_fijo"]),
        ),
        (
            "Puntos porcentaje redimidos (no monetario)",
            str(datos["descuento_redimido_porcentaje_puntos"]),
        ),
    ]


def exportar_resumen_excel() -> HttpResponse:
    datos = resumen_marketing()
    buffer = BytesIO()
    libro = xlsxwriter.Workbook(buffer, {"in_memory": True})
    hoja = libro.add_worksheet("Reportes")
    hoja.write_row(0, 0, ["Indicador", "Valor"])
    for idx, (titulo, valor) in enumerate(_filas_resumen(datos), start=1):
        hoja.write_row(idx, 0, [titulo, valor])
    libro.close()
    buffer.seek(0)
    respuesta = HttpResponse(
        buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    respuesta["Content-Disposition"] = (
        'attachment; filename="reporte-servicio-cliente.xlsx"'
    )
    return respuesta


def exportar_resumen_pdf() -> HttpResponse:
    datos = resumen_marketing()
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 10, "Reportes de servicio al cliente", ln=True)
    pdf.set_font("Helvetica", size=10)
    for titulo, valor in _filas_resumen(datos):
        pdf.multi_cell(0, 7, f"{titulo}: {valor}")
    contenido = pdf.output()
    respuesta = HttpResponse(contenido, content_type="application/pdf")
    respuesta["Content-Disposition"] = 'inline; filename="reporte-servicio-cliente.pdf"'
    return respuesta
