"""API — configuración contable de conceptos de venta."""

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.contabilidad.errors.errores_config_conceptos_venta import (
    ConfigConceptosVentaDatosInvalidosError,
    ConfigConceptosVentaPermissionError,
)
from ewoa.contabilidad.errors.errores_contabilidad import (
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)
from ewoa.contabilidad.services.config_conceptos_venta_service import (
    ConfigConceptosVentaService,
)

_ERRORES = (
    ConfigConceptosVentaPermissionError,
    ConfigConceptosVentaDatosInvalidosError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasInactivaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)


class ConfigConceptosVentaView(APIView):
    """GET/PUT ``/api/contabilidad/config-conceptos-venta/``"""

    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "put", "patch", "head", "options"]

    def get(self, request):
        try:
            data = ConfigConceptosVentaService.obtener(user=request.user)
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": "Configuración de conceptos de venta", "data": data},
            status=status.HTTP_200_OK,
        )

    def put(self, request):
        return self._guardar(request)

    def patch(self, request):
        return self._guardar(request)

    def _guardar(self, request):
        try:
            data = ConfigConceptosVentaService.guardar(
                user=request.user,
                payload=request.data,
            )
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {
                "message": "Configuración de conceptos de venta actualizada",
                "data": data,
            },
            status=status.HTTP_200_OK,
        )
