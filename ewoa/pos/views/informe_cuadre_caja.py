"""GET /api/pos/informe/cuadre-caja/ — JSON o PDF tirilla."""

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.pos.errors.errores_control_diario import (
    PosControlDiarioDatosError,
    PosControlDiarioDiaNoExisteInformeError,
    PosControlDiarioPermissionError,
)
from ewoa.pos.services.informe_cuadre_caja_service import InformeCuadreCajaService


class InformeCuadreCajaView(APIView):
    """
    Query: fecha (YYYY-MM-DD), bodega|bodega_id (opcional, debe coincidir con la del usuario),
    imprimir=true|false (default false).
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        try:
            return InformeCuadreCajaService.respuesta_desde_peticion(
                request.user, request
            )
        except (
            PosControlDiarioPermissionError,
            PosControlDiarioDatosError,
            PosControlDiarioDiaNoExisteInformeError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)
