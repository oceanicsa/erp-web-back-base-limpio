from __future__ import annotations

import base64
from io import BytesIO

from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from ewoa.core.utils.exporter_excel_pdf import get_logo_por_defecto
from ewoa.core.utils.s3_logo_empresa import get_logo_empresa_for_pdf

TEXT_DARK = (28 / 255, 29 / 255, 31 / 255)
TEXT_MUTED = (106 / 255, 111 / 255, 115 / 255)
NAVY = (11 / 255, 36 / 255, 71 / 255)
ACCENT = (235 / 255, 131 / 255, 68 / 255)

PAGE_WIDTH = 280 * mm
PAGE_HEIGHT = 140 * mm
PAGE_SIZE = (PAGE_WIDTH, PAGE_HEIGHT)

FOOTER_HEIGHT = 28 * mm
BODY_LINE_LEADING_PT = 13


def generar_diploma_pdf_bytes(
    *,
    nombre_negocio: str,
    fecha_inicio_texto: str,
    movimientos: int,
    certificado_numero: str | None = None,
    cuerpo: str | None = None,
    cierre: str = "Este logro marca el inicio de un camino de crecimiento continuo.",
    estadisticas: list[dict[str, str]] | None = None,
) -> bytes:
    buffer = BytesIO()
    width, height = PAGE_SIZE
    c = canvas.Canvas(buffer, pagesize=PAGE_SIZE)

    margin_x = 20 * mm
    margin_y = 14 * mm

    c.setFillColorRGB(1, 1, 1)
    c.rect(0, 0, width, height, fill=1, stroke=0)

    logo = _resolver_logo_imagen()
    _draw_watermark_logo(c, width, height, logo=logo)

    c.setFillColorRGB(*ACCENT)
    c.rect(0, height - 2.5 * mm, width, 2.5 * mm, fill=1, stroke=0)
    c.setFillColorRGB(*NAVY)
    c.rect(0, 0, width, 1.5 * mm, fill=1, stroke=0)

    top_y = height - margin_y - 4 * mm

    if certificado_numero:
        c.setFillColorRGB(*NAVY)
        c.setFont("Helvetica-Bold", 8)
        c.drawRightString(
            width - margin_x,
            top_y,
            f"Certificado n.º {certificado_numero}",
        )
        c.drawRightString(width - margin_x, top_y - 11, "Oceanic ERP")

    logo_h = 20 * mm
    logo_center_y = height - margin_y - 8 * mm
    _draw_logo_centered(
        c, width / 2, logo_center_y, max_w=62 * mm, max_h=logo_h, logo=logo
    )

    c.setFillColorRGB(*TEXT_MUTED)
    c.setFont("Helvetica-Bold", 7)
    kicker_y = logo_center_y - logo_h - 4 * mm
    c.drawCentredString(width / 2, kicker_y, "CERTIFICADO DE FINALIZACIÓN")

    footer_y = margin_y + 4 * mm
    footer_divider_y = footer_y + FOOTER_HEIGHT
    content_width = width - 2 * margin_x

    y = kicker_y - 12 * mm
    c.setFillColorRGB(*TEXT_DARK)
    c.setFont("Helvetica", 18)
    c.drawString(margin_x, y, "Diploma al Primer Mes")

    y -= 12 * mm
    body = cuerpo or (
        f"Se confiere el presente reconocimiento a {nombre_negocio} "
        f"por haber completado su primer mes de operación en Oceanic ERP, "
        f"con {movimientos} movimientos registrados."
    )
    body_font = "Helvetica"
    body_size = 9
    body_lines = _wrap_line_width(
        c,
        body,
        font_name=body_font,
        font_size=body_size,
        max_width=content_width * 0.78,
    )
    line_step_mm = BODY_LINE_LEADING_PT * 0.352778

    text_obj = c.beginText(margin_x, y)
    text_obj.setFont(body_font, body_size)
    text_obj.setFillColorRGB(*TEXT_MUTED)
    text_obj.setLeading(BODY_LINE_LEADING_PT)
    for line in body_lines:
        text_obj.textLine(line)
    c.drawText(text_obj)

    body_bottom_y = y - max(1, len(body_lines) - 1) * line_step_mm - 2 * mm
    name_baseline_y = body_bottom_y - 11 * mm
    min_gap_above_footer = 6 * mm
    if name_baseline_y < footer_divider_y + min_gap_above_footer:
        name_baseline_y = footer_divider_y + min_gap_above_footer

    c.setFillColorRGB(*TEXT_DARK)
    c.setFont("Times-Italic", 20)
    c.drawString(
        margin_x,
        name_baseline_y,
        _truncar_a_ancho(
            c,
            nombre_negocio,
            font_name="Times-Italic",
            font_size=20,
            max_width=content_width,
        ),
    )

    stats = estadisticas or [
        {"etiqueta": "Fecha de inicio", "valor": fecha_inicio_texto},
        {"etiqueta": "Movimientos registrados", "valor": str(movimientos)},
    ]
    stats = stats[:4]
    total_cols = len(stats) + 1
    col_w = (width - 2 * margin_x) / total_cols

    c.setStrokeColorRGB(0.9, 0.91, 0.93)
    c.setLineWidth(0.5)
    c.line(margin_x, footer_divider_y, width - margin_x, footer_divider_y)

    for index, stat in enumerate(stats):
        _draw_footer_col(
            c,
            x=margin_x + col_w * index,
            y=footer_y,
            label=stat["etiqueta"],
            value=stat["valor"],
            width=col_w - 6 * mm,
        )

    _draw_signature_col(
        c,
        x=margin_x + col_w * len(stats),
        y=footer_y,
        width=col_w - 6 * mm,
        cierre=cierre,
    )

    c.showPage()
    c.save()
    return buffer.getvalue()


def _resolver_logo_imagen() -> ImageReader | None:
    logo_data = get_logo_empresa_for_pdf()
    if not logo_data:
        try:
            logo_b64 = get_logo_por_defecto()
            logo_data = (
                logo_b64,
                "image/jpeg" if logo_b64.startswith("/9j/") else "image/png",
            )
        except Exception:
            return None
    try:
        logo_bytes = base64.b64decode(logo_data[0])
        return ImageReader(BytesIO(logo_bytes))
    except Exception:
        return None


def _draw_logo_centered(
    c: canvas.Canvas,
    center_x: float,
    y: float,
    *,
    max_w: float,
    max_h: float,
    logo: ImageReader | None,
) -> None:
    if logo is None:
        _draw_brand_mark(c, center_x - 20 * mm, y)
        return

    iw, ih = logo.getSize()
    scale = min(max_w / iw, max_h / ih)
    draw_w = iw * scale
    draw_h = ih * scale
    c.drawImage(
        logo,
        center_x - draw_w / 2,
        y - draw_h,
        width=draw_w,
        height=draw_h,
        mask="auto",
        preserveAspectRatio=True,
    )


def _draw_watermark_logo(
    c: canvas.Canvas, width: float, height: float, *, logo: ImageReader | None
) -> None:
    if logo is None:
        return

    max_w = width * 0.42
    max_h = height * 0.55
    iw, ih = logo.getSize()
    scale = min(max_w / iw, max_h / ih)
    draw_w = iw * scale
    draw_h = ih * scale
    x = (width - draw_w) / 2
    y = (height - draw_h) / 2 - 4 * mm

    c.saveState()
    c.setFillAlpha(0.06)
    c.drawImage(
        logo,
        x,
        y,
        width=draw_w,
        height=draw_h,
        mask="auto",
        preserveAspectRatio=True,
    )
    c.restoreState()


def _draw_brand_mark(c: canvas.Canvas, x: float, y: float) -> None:
    c.setStrokeColorRGB(*NAVY)
    c.setLineWidth(1.2)
    c.circle(x + 4 * mm, y - 1.5 * mm, 3.5 * mm, stroke=1, fill=0)
    c.setFillColorRGB(*ACCENT)
    c.circle(x + 4 * mm, y - 1.5 * mm, 1 * mm, stroke=0, fill=1)
    c.setFillColorRGB(*NAVY)
    c.setFont("Helvetica-Bold", 12)
    c.drawString(x + 10 * mm, y - 2.5 * mm, "Oceanic")


def _draw_accent_line(c: canvas.Canvas, *, x: float, y: float, width: float) -> None:
    c.setStrokeColorRGB(*ACCENT)
    c.setLineWidth(1.2)
    c.line(x, y + 12, x + width, y + 12)


def _draw_footer_col(
    c: canvas.Canvas, *, x: float, y: float, label: str, value: str, width: float
) -> None:
    _draw_accent_line(c, x=x, y=y, width=width)
    c.setFillColorRGB(*TEXT_MUTED)
    c.setFont("Helvetica", 8)
    c.drawString(x, y - 1, label)
    c.setFillColorRGB(*TEXT_DARK)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(x, y - 13, value)


def _draw_signature_col(
    c: canvas.Canvas, *, x: float, y: float, width: float, cierre: str
) -> None:
    _draw_accent_line(c, x=x, y=y, width=width)
    c.setFillColorRGB(*NAVY)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(x, y - 1, "Equipo Oceanic")
    c.setFillColorRGB(*TEXT_MUTED)
    c.setFont("Helvetica-Oblique", 7.5)
    max_chars = max(12, int(width / (2.2 * mm)))
    cierre_lines = _wrap_line(cierre, max_chars)[:2]
    line_y = y - 13
    for line in cierre_lines:
        c.drawString(x, line_y, line)
        line_y -= 9


def _truncar_a_ancho(
    c: canvas.Canvas,
    text: str,
    *,
    font_name: str,
    font_size: float,
    max_width: float,
) -> str:
    if c.stringWidth(text, font_name, font_size) <= max_width:
        return text

    ellipsis = "…"
    disponible = max_width - c.stringWidth(ellipsis, font_name, font_size)
    recortado = ""
    for char in text:
        if c.stringWidth(recortado + char, font_name, font_size) > disponible:
            break
        recortado += char
    return f"{recortado.rstrip()}{ellipsis}"


def _wrap_line_width(
    c: canvas.Canvas,
    text: str,
    *,
    font_name: str,
    font_size: float,
    max_width: float,
) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if c.stringWidth(candidate, font_name, font_size) <= max_width:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _wrap_line(text: str, max_chars: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines
