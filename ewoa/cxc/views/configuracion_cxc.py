"""Endpoint de configuración funcional CxC."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.services.configuracion_cxc_service import ConfiguracionCxcService
from ewoa.utils.permissions import get_dynamic_permissions


class ConfiguracionCxcView(APIView):
    """GET/POST de configuración de CxC."""

    permission_classes = [
        get_dynamic_permissions(["cxc.view_recibocaja"], methods=["GET"]),
        get_dynamic_permissions(["cxc.change_recibocaja"], methods=["POST"]),
    ]

    def get(self, request):
        try:
            result = ConfiguracionCxcService.obtener(request.user)
            return Response(result, status=status.HTTP_200_OK)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    def post(self, request):
        try:
            result = ConfiguracionCxcService.registrar(request.user, request.data)
            return Response(result, status=status.HTTP_200_OK)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)
