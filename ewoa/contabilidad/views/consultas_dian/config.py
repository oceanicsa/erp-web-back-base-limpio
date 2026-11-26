"""Vista GET/PATCH configuración de credenciales DIAN."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.contabilidad.errors.errores_consultas_dian import ConsultasDianPermissionError
from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.services.consultas_dian_config_service import (
    ConsultasDianConfigService,
)
from ewoa.utils.permissions import get_dynamic_permissions


class ConsultasDianConfigView(APIView):
    """GET → config pública. PATCH → guardar credenciales."""

    permission_classes = [
        get_dynamic_permissions(["contabilidad.view_plandecuentas"], methods=["GET"]),
        get_dynamic_permissions(
            ["contabilidad.change_plandecuentas"], methods=["PATCH"]
        ),
    ]

    def get(self, request):
        try:
            result = ConsultasDianConfigService.obtener_config(request.user)
            return Response(result, status=status.HTTP_200_OK)
        except ContabilidadError as exc:
            return Response(exc.detail, status=exc.status_code)

    def patch(self, request):
        try:
            result = ConsultasDianConfigService.guardar_config(
                request.user, request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except ContabilidadError as exc:
            return Response(exc.detail, status=exc.status_code)
