"""Vista para registrar resolución de pruebas de habilitación en Faclatam."""

import logging

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import ViewSet

from ewoa.core.middleware import set_current_user
from ewoa.inventory.errors.errores_faclatam import (
    FaclatamEmpresaRequiredError,
    FaclatamError,
)
from ewoa.inventory.services.resolucion_pruebas_faclatam_service import (
    ResolucionPruebasFaclatamService,
)

logger = logging.getLogger(__name__)


class OperadorTecnologicoViewSet(ViewSet):
    """ViewSet para operador tecnológico (resolución de pruebas Faclatam)."""

    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=["post"], url_path="resolucion-pruebas")
    def resolucion_pruebas(self, request):
        """POST: Registrar resolución de pruebas de habilitación en Faclatam (envío a cola SQS)."""
        set_current_user(request.user)

        try:
            service = ResolucionPruebasFaclatamService()
            result = service.registrar_resolucion_pruebas(request.user)
            return Response(result, status=status.HTTP_201_CREATED)
        except (FaclatamEmpresaRequiredError, FaclatamError) as e:
            return Response(e.detail, status=e.status_code)
