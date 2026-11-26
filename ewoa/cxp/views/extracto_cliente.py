"""Endpoint para consultar extracto de proveedores CxP."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.services.extracto_cliente_cxp_excel_service import (
    ExtractoClienteCxpExcelService,
)
from ewoa.cxp.services.extracto_cliente_cxp_service import ExtractoClienteCxpService
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import parse_bool_param


class ExtractoClienteCxpView(APIView):
    permission_classes = [
        get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
    ]

    def get(self, request):
        try:
            if parse_bool_param(request.query_params, "excel", default=False):
                return ExtractoClienteCxpExcelService.export_excel(request)
            if parse_bool_param(request.query_params, "imprimir", default=False):
                return ExtractoClienteCxpService.generar_pdf(request)
            result = ExtractoClienteCxpService.consultar(
                request.user,
                request.query_params,
            )
            return Response(result, status=status.HTTP_200_OK)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)
