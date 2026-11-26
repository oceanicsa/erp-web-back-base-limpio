"""
View: Solicitud automática de certificado digital vía Camerfirma (RPA).

Endpoint: POST /habilitacion-dian/certificado/solicitar-camerfirma/

Flujo:
    1. Frontend envía formulario multipart (datos + PDFs adjuntos).
    2. Django valida con SolicitudCertificadoCamerfirmaSerializer.
    3. Se reenvía al microservicio RPA de Node.js que llena
       automáticamente el formulario web de Camerfirma Colombia.
    4. Se retorna el resultado al frontend.
"""

import logging

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.serializers.habilitacion_dian import (
    SolicitudCertificadoCamerfirmaSerializer,
)
from ewoa.core.services.rpa_camerfirma_service import RPACamerfirmaService
from ewoa.core.views.habilitacion_dian._helpers import _error, _get_empresa

logger = logging.getLogger(__name__)
LOG_PREFIX = "[habilitacion-dian][certificado-camerfirma]"

# Campos de archivo PDF aceptados por Camerfirma
_FILE_FIELDS = frozenset(
    [
        "cedula_pdf",
        "cedula_juridica_pdf",
        "rut_pdf",
        "existencia_legal_pdf",
    ]
)


class SolicitarCertificadoCamerfirmaView(APIView):
    """
    POST: Recibe datos + PDFs y delega al RPA para completar
    el formulario de Camerfirma Colombia automáticamente.

    Content-Type: multipart/form-data
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        # ── 1. Combinar datos de texto + archivos para el serializer ──
        combined_data = (
            request.data.dict() if hasattr(request.data, "dict") else dict(request.data)
        )
        for field in _FILE_FIELDS:
            if field in request.FILES:
                combined_data[field] = request.FILES[field]

        serializer = SolicitudCertificadoCamerfirmaSerializer(data=combined_data)
        if not serializer.is_valid():
            logger.warning("%s Datos inválidos: %s", LOG_PREFIX, serializer.errors)
            return _error("Datos inválidos.", errors=serializer.errors)

        data = serializer.validated_data
        empresa = _get_empresa(request)
        empresa_info = empresa.nit if empresa else "(sin empresa)"

        logger.info(
            "%s Usuario %s solicita certificado para %s",
            LOG_PREFIX,
            request.user,
            empresa_info,
        )

        # ── 2. Separar archivos de campos de texto ────────────────────
        archivos = {}
        datos_formulario = {}
        for key, value in data.items():
            if key in _FILE_FIELDS:
                if value is not None:
                    archivos[key] = value
            elif key != "aceptaDatos":
                datos_formulario[key] = str(value) if value is not None else ""

        # Siempre erp — el origen es este sistema
        datos_formulario["destino"] = "erp"

        # ── 3. Invocar RPA ────────────────────────────────────────────
        result = RPACamerfirmaService().solicitar_certificado(
            datos_formulario=datos_formulario,
            archivos=archivos or None,
        )

        # ── 4. Evaluar respuesta ──────────────────────────────────────
        automation = result.get("automation", {})
        rpa_success = automation.get("success", result.get("success", False))
        rpa_message = (
            automation.get("message")
            or result.get("mensaje")
            or result.get("message")
            or "Sin mensaje"
        )

        if rpa_success:
            logger.info(
                "%s Exitoso para %s (%.2fs)",
                LOG_PREFIX,
                empresa_info,
                float(result.get("duracion_segundos", 0)),
            )
            return Response(
                {
                    "success": True,
                    "message": rpa_message,
                    "data": automation.get("data", {}),
                }
            )

        logger.warning("%s Error para %s: %s", LOG_PREFIX, empresa_info, rpa_message)
        return _error(rpa_message, http_status=status.HTTP_502_BAD_GATEWAY)
