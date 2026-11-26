"""Export PDF — Consulta de movimientos contables."""

from __future__ import annotations

from io import BytesIO
from typing import Any

from django.http import FileResponse
from django.template.loader import render_to_string
from weasyprint import HTML

from ewoa.contabilidad.services.movimiento_consulta_service import (
    MovimientoConsultaService,
)

_PLANTILLA = "pdf_templates/movimiento_consulta.html"


class MovimientoConsultaPdfService:
    @classmethod
    def export_pdf(cls, request) -> FileResponse:
        bundle = MovimientoConsultaService.build_pdf_bundle(request)
        html_string = render_to_string(_PLANTILLA, bundle["ctx"])
        pdf_bytes = HTML(
            string=html_string,
            base_url=(
                request.build_absolute_uri("/")
                if request and hasattr(request, "build_absolute_uri")
                else None
            ),
        ).write_pdf()
        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{bundle["filename_pdf"]}"'
        return response
