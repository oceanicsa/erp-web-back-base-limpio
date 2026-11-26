"""API — resumen de progreso de parametrización contable."""

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.contabilidad.errors.errores_config_conceptos_venta import (
    ConfigConceptosVentaPermissionError,
)
from ewoa.contabilidad.services.parametros_contables_resumen_service import (
    ParametrosContablesResumenService,
)

_ERRORES = (ConfigConceptosVentaPermissionError,)


class ParametrosContablesResumenView(APIView):
    """GET ``/api/contabilidad/parametros-resumen/``"""

    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "head", "options"]

    def get(self, request):
        try:
            data = ParametrosContablesResumenService.resumen(user=request.user)
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {
                "message": "Resumen de parametrización contable",
                "data": data,
            },
            status=status.HTTP_200_OK,
        )
