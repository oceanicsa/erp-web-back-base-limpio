"""GET /api/pos/informe/tirilla-cierre/ — copia consulta (JSON o PDF)."""

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.pos.errors.errores_control_diario import (
    PosControlDiarioDatosError,
    PosControlDiarioPermissionError,
)
from ewoa.pos.errors.errores_informe_tirilla_cierre import PosInformeTirillaCierreError
from ewoa.pos.services.informe_tirilla_cierre_service import InformeTirillaCierreService


class InformeTirillaCierreView(APIView):
    """
    Query (requeridos salvo cerrado_por e imprimir):
    - fecha_inicial, fecha_final (YYYY-MM-DD)
    - bodega o bodega_id: obligatorio; debe ser el id de la bodega del usuario
      (no se permite consultar otra caja).
    Opcionales: tipos_doc (ids FV/remisión, coma-separados), cerrado_por (texto en PDF),
    imprimir=true|false (PDF).
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        try:
            return InformeTirillaCierreService.respuesta_desde_peticion(
                request.user, request
            )
        except (
            PosControlDiarioPermissionError,
            PosControlDiarioDatosError,
            PosInformeTirillaCierreError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)
