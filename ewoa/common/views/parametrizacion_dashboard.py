from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.common.serializers.parametrizacion_dashboard import (
    ParametrizacionDashboardVisibilidadSerializer,
)
from ewoa.common.services.parametrizacion_dashboard_service import (
    ParametrizacionDashboardService,
)


class ParametrizacionDashboardView(APIView):
    """Lista widgets parametrizables y actualiza visibilidad por empresa."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        widgets = ParametrizacionDashboardService.obtener_listado_widgets()
        return Response(
            {
                "message": "Parametrización del dashboard obtenida exitosamente",
                "data": {
                    "widgets": widgets,
                    "mapa": ParametrizacionDashboardService.obtener_mapa_visibilidad(),
                },
            }
        )

    def patch(self, request):
        serializer = ParametrizacionDashboardVisibilidadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        mapa = ParametrizacionDashboardService.establecer_visibilidad(
            user=request.user,
            codigo=serializer.validated_data["codigo"],
            visualizar=serializer.validated_data["visualizar"],
        )
        return Response(
            {
                "message": "Visibilidad del widget actualizada exitosamente",
                "data": {"mapa": mapa},
            },
            status=status.HTTP_200_OK,
        )
