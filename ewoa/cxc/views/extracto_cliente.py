"""Endpoint para consultar extracto de cartera por cliente."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.services.extracto_cliente_cxc_excel_service import (
    ExtractoClienteCxcExcelService,
)
from ewoa.cxc.services.extracto_cliente_cxc_service import ExtractoClienteCxcService
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import parse_bool_param


class ExtractoClienteCxcView(APIView):
    permission_classes = [
        get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
    ]

    def get(self, request):
        try:
            if parse_bool_param(request.query_params, "excel", default=False):
                return ExtractoClienteCxcExcelService.export_excel(request)
            if parse_bool_param(request.query_params, "imprimir", default=False):
                return ExtractoClienteCxcService.generar_pdf(request)
            result = ExtractoClienteCxcService.consultar(
                request.user,
                request.query_params,
            )
            return Response(result, status=status.HTTP_200_OK)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)
