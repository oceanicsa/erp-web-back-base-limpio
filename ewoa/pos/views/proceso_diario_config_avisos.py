"""GET avisos previos al cambio de configuración de proceso diario."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.views.configuracion_general import _company_db_alias_for_request
from ewoa.pos.services.proceso_diario_config_service import ProcesoDiarioConfigService
from ewoa.utils.permissions import get_dynamic_permissions


class ProcesoDiarioConfigAvisosView(APIView):
    """
    GET /api/pos/proceso-diario/avisos-cambio-config/

    Lista bloqueos actuales (día abierto, mesas, KDS, precuentas) para la UI.
    """

    permission_classes = [
        get_dynamic_permissions(["core.view_configuraciongeneral"], methods=["GET"])
    ]

    def get(self, request, *args, **kwargs):
        db_alias = _company_db_alias_for_request(request)
        if not db_alias:
            return Response(
                {
                    "message": "No se pudo conectar con la base de datos de la empresa",
                    "errors": [
                        {
                            "code": "CONFIG_DB",
                            "message": (
                                "La sesión no tiene una empresa con base de datos "
                                "disponible."
                            ),
                            "solution": (
                                "Cierre sesión e ingrese de nuevo, o contacte al "
                                "administrador."
                            ),
                            "field": None,
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        avisos = ProcesoDiarioConfigService.obtener_avisos_cambio_config(db_alias)
        return Response(
            {
                "message": "Avisos para cambio de configuración proceso diario",
                "data": {"avisos": avisos},
            },
            status=status.HTTP_200_OK,
        )
