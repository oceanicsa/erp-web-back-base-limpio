from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.pos.errors.errores_kds_seccion import (
    KdsSeccionNotFoundError,
    KdsSeccionPermissionError,
    KdsSinTurnoOperativoAbiertoError,
)
from ewoa.pos.services.kds_pedidos_services import KdsPedidosService
from ewoa.utils.permissions import get_dynamic_permissions


class KdsPedidosView(APIView):
    """
    POST /api/pos/kds-pedidos/
    Lista documentos del turno POS abierto (fecha_cierre) con ítems comandados
    para la sección KDS indicada.
    """

    permission_classes = [
        get_dynamic_permissions(
            [
                "inventory.view_documento",
                "pos.view_poskdsseccion",
            ],
            methods=["POST"],
        )
    ]

    def post(self, request, *args, **kwargs):
        try:
            result = KdsPedidosService.listar_pedidos(request.user, request.data)
            return Response(
                {"message": "Pedidos de Sección", "data": result},
                status=status.HTTP_200_OK,
            )
        except ValidationError as e:
            return Response(e.detail, status=status.HTTP_400_BAD_REQUEST)
        except (
            KdsSeccionPermissionError,
            KdsSeccionNotFoundError,
            KdsSinTurnoOperativoAbiertoError,
        ) as e:
            return Response(e.detail, status=e.status_code)
