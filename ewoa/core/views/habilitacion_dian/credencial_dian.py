"""
View: credenciales MUISCA del paso de resoluciones.

GET  /habilitacion-dian/resoluciones/credenciales/
PUT  /habilitacion-dian/resoluciones/credenciales/
"""

import logging

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.serializers.habilitacion_dian.credenciales import (
    GuardarCredencialDianHabilitacionSerializer,
)
from ewoa.core.services.credencial_dian_habilitacion_service import (
    CredencialDianHabilitacionService,
)
from ewoa.core.views.habilitacion_dian._helpers import _error, _get_empresa

logger = logging.getLogger(__name__)
LOG_PREFIX = "[habilitacion-dian][credenciales]"


class CredencialDianHabilitacionView(APIView):
    """Lee y guarda las credenciales DIAN de la empresa actual."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _get_empresa(request):
            return _error(
                "El usuario no tiene una empresa asignada. "
                "Contacte al administrador."
            )
        return Response(
            {
                "success": True,
                "data": CredencialDianHabilitacionService.obtener(),
            }
        )

    def put(self, request):
        if not _get_empresa(request):
            return _error(
                "El usuario no tiene una empresa asignada. "
                "Contacte al administrador."
            )
        serializer = GuardarCredencialDianHabilitacionSerializer(data=request.data)
        if not serializer.is_valid():
            return _error("Datos inválidos.", errors=serializer.errors)
        data = CredencialDianHabilitacionService.guardar(serializer.validated_data)
        logger.info("%s Usuario %s guardó credenciales", LOG_PREFIX, request.user.pk)
        return Response(
            {
                "success": True,
                "message": "Credenciales guardadas.",
                "data": data,
            }
        )
