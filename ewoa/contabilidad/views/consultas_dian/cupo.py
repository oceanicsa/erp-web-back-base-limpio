"""GET cupo mensual Consultas DIAN."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.services.consultas_dian_quota_service import (
    ConsultasDianQuotaService,
)
from ewoa.utils.permissions import get_dynamic_permissions

_PERM_VIEW = get_dynamic_permissions(
    ["contabilidad.view_plandecuentas"], methods=["GET"]
)


class ConsultasDianCupoView(APIView):
    permission_classes = [_PERM_VIEW]

    def get(self, request):
        try:
            estado = ConsultasDianQuotaService.obtener_estado(user=request.user)
            return Response(
                {
                    "message": "Cupo Consultas DIAN",
                    "data": ConsultasDianQuotaService.estado_a_dict(estado),
                },
                status=status.HTTP_200_OK,
            )
        except ContabilidadError as exc:
            return Response(exc.detail, status=exc.status_code)
