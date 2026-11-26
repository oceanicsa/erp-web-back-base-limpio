"""Renderers DRF para respuestas binarias (PDF, Excel) en acciones de informes."""

from rest_framework.renderers import BaseRenderer, JSONRenderer


class PdfFileRenderer(BaseRenderer):
    """Negociación Accept: application/pdf en ViewSets que devuelven FileResponse."""

    media_type = "application/pdf"
    format = "pdf"
    charset = None

    def render(self, data, accepted_media_type=None, renderer_context=None):
        return data


class ExcelFileRenderer(BaseRenderer):
    """Negociación Accept para exportaciones Excel en acciones de informes."""

    media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    format = "xlsx"
    charset = None

    def render(self, data, accepted_media_type=None, renderer_context=None):
        return data


INFORME_BINARIO_RENDERERS = [JSONRenderer, PdfFileRenderer, ExcelFileRenderer]
