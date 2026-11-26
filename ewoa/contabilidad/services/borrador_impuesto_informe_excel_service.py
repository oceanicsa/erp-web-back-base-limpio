"""
Export Excel — previsualización borrador de impuestos (Fase 2).
"""

from __future__ import annotations

import base64
import logging
from datetime import datetime
from io import BytesIO
from typing import Any

import xlsxwriter
from django.http import HttpResponse
from PIL import Image

from ewoa.cxc.utils.informe_cxc_excel_formats import crear_formatos_informe_cxc

_SHEET = "Borrador impuestos"
logger = logging.getLogger(__name__)

# Tamaño visual del logo en el encabezado (px).
_LOGO_MAX_PX = 72


class BorradorImpuestoInformeExcelService:
    """Genera Excel tabular a partir del contexto de previsualización."""

    @classmethod
    def _bytes_logo(cls, logo_base64: str) -> bytes:
        raw = (logo_base64 or "").strip()
        if not raw:
            return b""
        if raw.startswith("data:") and "," in raw:
            raw = raw.split(",", 1)[1]
        return base64.b64decode(raw)

    @classmethod
    def _preparar_imagen_logo(cls, logo_data: bytes) -> tuple[BytesIO, str]:
        """
        Redimensiona el logo a un tamaño de encabezado usable.

        xlsxwriter 3.x no acepta width/height en insert_image; un JPEG 900×900
        sin escala cubre docenas de filas y en la práctica no se ve el logo.
        """
        img = Image.open(BytesIO(logo_data))
        img.load()
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
        img.thumbnail((_LOGO_MAX_PX, _LOGO_MAX_PX), Image.Resampling.LANCZOS)

        buf = BytesIO()
        if img.mode == "RGBA" or (img.format or "").upper() == "PNG":
            img.save(buf, format="PNG")
            filename = "logo.png"
        else:
            if img.mode != "RGB":
                img = img.convert("RGB")
            img.save(buf, format="JPEG", quality=90)
            filename = "logo.jpg"
        buf.seek(0)
        return buf, filename

    @classmethod
    def _insertar_logo(
        cls,
        ws,
        logo_base64: str,
        *,
        row: int = 0,
        col: int = 0,
    ) -> None:
        """Inserta logo (empresa u Oceanic) anclado a una celda."""
        if not logo_base64:
            return
        try:
            logo_data = cls._bytes_logo(logo_base64)
            if not logo_data:
                return
            image_data, filename = cls._preparar_imagen_logo(logo_data)
            # object_position=2 → editAs=oneCell (no se estira con el merge del título).
            ws.insert_image(
                row,
                col,
                filename,
                {
                    "image_data": image_data,
                    "x_offset": 4,
                    "y_offset": 4,
                    "object_position": 2,
                },
            )
        except Exception:
            logger.exception("No se pudo insertar el logo en el Excel de borrador")

    @classmethod
    def export_excel(cls, ctx: dict[str, Any]) -> HttpResponse:
        filtros = ctx.get("filtros") or {}
        empresa = ctx.get("empresa") or {}
        casillas = ctx.get("casillas") or []
        es_ica = bool(ctx.get("es_ica"))
        last_col = 6 if es_ica else 5

        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        fmts = crear_formatos_informe_cxc(workbook)
        ws = workbook.add_worksheet(_SHEET[:31])
        ws.set_column(0, 0, 12)
        ws.set_column(1, 1, 14)
        ws.set_column(2, 2, 48)
        ws.set_column(3, 3, 22)
        ws.set_column(4, 5, 16)
        if es_ica:
            ws.set_column(6, 6, 20)
        ws.set_row(0, 56)
        ws.set_row(1, 22)
        ws.set_row(2, 42)

        cls._insertar_logo(ws, ctx.get("logo_base64") or "")

        row = 0
        ws.merge_range(
            row,
            1,
            row,
            last_col,
            ctx.get("titulo_informe") or "Borrador de impuestos",
            fmts["title"],
        )
        row += 1
        subtitulo = (
            ctx.get("subtitulo_informe") or filtros.get("formulario_dian") or ""
        ).strip()
        if subtitulo:
            ws.merge_range(row, 1, row, last_col, subtitulo, fmts["filtro_valor"])
            row += 1
        razon = str(empresa.get("razon_social") or "").strip()
        nit_txt = empresa.get("nit") or "N/A"
        fg = ctx.get("fecha_generacion")
        gen_txt = fg.strftime("%d/%m/%Y %H:%M") if isinstance(fg, datetime) else ""
        ws.merge_range(
            row,
            1,
            row,
            last_col,
            f"{razon}\nNit: {nit_txt}\n{gen_txt}".strip(),
            fmts["empresa_meta"],
        )
        row += 2

        ws.write(row, 0, "Período", fmts["filtro_label"])
        ws.write(row, 1, filtros.get("periodo", ""), fmts["filtro_valor"])
        ws.write(row, 2, "Formulario", fmts["filtro_label"])
        ws.write(row, 3, filtros.get("formulario_dian", ""), fmts["filtro_valor"])
        ws.write(row, 4, "Estado", fmts["filtro_label"])
        ws.write(row, 5, filtros.get("estado", ""), fmts["filtro_valor"])
        row += 2

        headers = ["Orden", "Casilla", "Concepto", "Sección", "Valor", "Origen"]
        if es_ica:
            headers.append("Actividad")
        for col, h in enumerate(headers):
            ws.write(row, col, h, fmts["th"])
        row += 1

        for fila in casillas:
            ws.write(row, 0, fila.get("orden", ""), fmts["td"])
            ws.write(row, 1, fila.get("numero_casilla", ""), fmts["td"])
            ws.write(row, 2, fila.get("concepto", ""), fmts["td"])
            ws.write(row, 3, fila.get("seccion", ""), fmts["td"])
            valor = fila.get("valor_efectivo")
            ws.write(row, 4, valor if valor is not None else "", fmts["num"])
            ws.write(row, 5, fila.get("origen") or "", fmts["td"])
            if es_ica:
                ws.write(row, 6, fila.get("actividad_municipio", ""), fmts["td"])
            row += 1

        workbook.close()

        output.seek(0)
        nombre = ctx.get("nombre_archivo") or "borrador_impuestos.xlsx"
        response = HttpResponse(
            output.read(),
            content_type=(
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ),
        )
        response["Content-Disposition"] = f'attachment; filename="{nombre}"'
        return response
