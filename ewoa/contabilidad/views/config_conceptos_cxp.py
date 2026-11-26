"""API — configuración contable de conceptos CxP."""

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.contabilidad.errors.errores_config_conceptos_cxp import (
    ConfigConceptosCxpDatosInvalidosError,
    ConfigConceptosCxpPermissionError,
)
from ewoa.contabilidad.errors.errores_contabilidad import (
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)
from ewoa.contabilidad.services.config_conceptos_cxp_service import (
    ConfigConceptosCxpService,
)

_ERRORES = (
    ConfigConceptosCxpPermissionError,
    ConfigConceptosCxpDatosInvalidosError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasInactivaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)


class ConfigConceptosCxpView(APIView):
    """GET/PUT ``/api/contabilidad/config-conceptos-cxp/``"""

    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "put", "patch", "head", "options"]

    def get(self, request):
        try:
            data = ConfigConceptosCxpService.obtener(user=request.user)
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": "Configuración de conceptos CxP", "data": data},
            status=status.HTTP_200_OK,
        )

    def put(self, request):
        return self._guardar(request)

    def patch(self, request):
        return self._guardar(request)

    def _guardar(self, request):
        try:
            data = ConfigConceptosCxpService.guardar(
                user=request.user,
                payload=request.data,
            )
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {
                "message": "Configuración de conceptos CxP actualizada",
                "data": data,
            },
            status=status.HTTP_200_OK,
        )
