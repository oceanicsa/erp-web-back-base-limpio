from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


class VersionViewSet(viewsets.ViewSet):
    """ViewSet para la versión de la aplicación - sin autenticación"""

    permission_classes = [AllowAny]

    json_response = {
        "version": "3.0.0",
        "ultima_actualizacion": "2026-01-16",
        "notas_de_actualizacion": "Actualización de la aplicación para la versión 3.0.0",
    }

    @action(detail=False, methods=["get"], url_path="", url_name="version")
    def get_version(self, request):
        """Retorna la versión de la aplicación"""
        return Response(self.json_response, status=status.HTTP_200_OK)
