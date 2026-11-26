"""
View: Estado del wizard de habilitación DIAN.

Endpoint: GET/POST /habilitacion-dian/estado/

Estado actual:
    Stub — el estado del wizard se gestiona en el frontend (localStorage).
    Este endpoint existe para:
        - Evitar errores 404 cuando el frontend intenta sincronizar.
        - Reservar la ruta para futura persistencia en BD.

TODO: Implementar modelo EstadoHabilitacion para persistir el progreso
      del wizard entre sesiones/dispositivos.
"""

import logging

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

logger = logging.getLogger(__name__)
LOG_PREFIX = "[habilitacion-dian][estado-wizard]"


class EstadoWizardView(APIView):
    """
    GET:  Retorna el estado guardado del wizard (actualmente: stub).
    POST: Recibe el estado del wizard (actualmente: solo loguea, no persiste).
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(
            {
                "success": True,
                "message": "Estado no disponible en servidor.",
                "data": None,
            }
        )

    def post(self, request):
        logger.info("%s Usuario %s guarda estado del wizard", LOG_PREFIX, request.user)
        return Response(
            {
                "success": True,
                "message": "Estado recibido (persistencia pendiente).",
            }
        )
