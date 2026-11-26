"""
Vista de prueba para enviar notificaciones WebSocket.
Solo disponible en modo DEBUG/testing.
"""

import logging

from django.conf import settings
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ewoa.core.services.notification_service import enviar_notificacion_empresa

logger = logging.getLogger(__name__)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def enviar_notificacion_prueba(request):
    """
    Endpoint de prueba para enviar una notificación WebSocket a la empresa del usuario.

    Solo disponible si DEBUG=True o en entorno de testing.

    POST /api/notificaciones/prueba/
    Body:
        {
            "titulo": "Título de prueba",
            "mensaje": "Mensaje de prueba",
            "nivel": "success" | "error" | "warning" | "info"
        }
    """
    # Solo permitir en desarrollo/testing
    if not (
        settings.DEBUG or settings.TESTING if hasattr(settings, "TESTING") else False
    ):
        return Response(
            {"error": "Este endpoint solo está disponible en modo desarrollo/testing"},
            status=status.HTTP_403_FORBIDDEN,
        )

    # Obtener empresa_id del usuario autenticado
    user = request.user
    if not hasattr(user, "empresa") or not user.empresa:
        return Response(
            {"error": "El usuario no tiene una empresa asignada"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    empresa_id = user.empresa.id

    # Obtener datos del body
    titulo = request.data.get("titulo", "Notificación de prueba")
    mensaje = request.data.get("mensaje", "Esta es una notificación de prueba")
    nivel = request.data.get("nivel", "info")

    # Validar nivel
    niveles_validos = ["success", "error", "warning", "info"]
    if nivel not in niveles_validos:
        nivel = "info"

    # Enviar notificación
    try:
        enviar_notificacion_empresa(
            empresa_id=empresa_id,
            titulo=titulo,
            mensaje=mensaje,
            nivel=nivel,
        )

        return Response(
            {
                "success": True,
                "message": "Notificación enviada exitosamente",
                "empresa_id": empresa_id,
                "titulo": titulo,
                "mensaje": mensaje,
                "nivel": nivel,
            },
            status=status.HTTP_200_OK,
        )
    except Exception as e:
        logger.error(f"Error al enviar notificación de prueba: {e}", exc_info=True)
        return Response(
            {"error": f"Error al enviar notificación: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
