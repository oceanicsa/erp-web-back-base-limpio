"""Descarga temporal de PDF generados por OceanicIA."""

from __future__ import annotations

from io import BytesIO

from django.http import FileResponse, Http404
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from ewoa.ia.services.pdf_enlace_service import (
    obtener_registro_pdf,
    pdf_bytes_desde_registro,
)


class IaPdfPublicoView(APIView):
    """GET /api/ia/pdf/<token>/ — sin re-login (token de un solo uso en caché)."""

    permission_classes = (AllowAny,)
    authentication_classes: tuple = ()

    def get(self, _request, token: str):
        registro = obtener_registro_pdf(token)
        if not registro:
            raise Http404("Enlace de PDF expirado o inválido.")
        contenido = pdf_bytes_desde_registro(registro)
        if not contenido:
            raise Http404("PDF no disponible.")
        resp = FileResponse(
            BytesIO(contenido),
            content_type=registro.get("content_type") or "application/pdf",
        )
        nombre = registro.get("filename") or "informe.pdf"
        resp["Content-Disposition"] = f'inline; filename="{nombre}"'
        return resp
