"""POST del PDF de resolución DIAN para rellenar el modo manual."""

import logging

from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.services.resolucion_pdf_parser import extraer_datos_resolucion
from ewoa.core.views.habilitacion_dian._helpers import _error

logger = logging.getLogger(__name__)
LOG_PREFIX = "[habilitacion-dian][resolucion-pdf]"
_MAX_BYTES = 8 * 1024 * 1024


class ExtraerResolucionPdfView(APIView):
    """Extrae los campos de un PDF de resolución sin pasar por el RPA."""

    permission_classes = [IsAuthenticated]
    parser_classes = (MultiPartParser, FormParser)

    def post(self, request):
        archivo = request.FILES.get("file")
        if archivo is None:
            return _error("Adjunta el PDF de la resolución.")
        if archivo.size > _MAX_BYTES:
            return _error("El PDF supera el tamaño permitido (8 MB).")
        nombre = (archivo.name or "").lower()
        if not nombre.endswith(".pdf"):
            return _error("El archivo debe ser un PDF.")
        contenido = archivo.read()
        try:
            datos = extraer_datos_resolucion(contenido)
        except ValueError as exc:
            logger.warning("%s %s", LOG_PREFIX, exc)
            return _error(str(exc))
        return Response({"success": True, "datos_resolucion": datos})
