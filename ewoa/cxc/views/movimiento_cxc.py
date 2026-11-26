"""Endpoints de consulta y reportes de movimiento CxC."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.services.movimiento_cxc_excel_service import MovimientoCxcExcelService
from ewoa.cxc.services.movimiento_cxc_service import MovimientoCxcService
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import parse_bool_param


class MovimientoCxcView(APIView):
    permission_classes = [
        get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
    ]

    def get(self, request):
        try:
            if parse_bool_param(request.query_params, "excel", default=False):
                return MovimientoCxcExcelService.export_excel_consulta(request)
            if parse_bool_param(request.query_params, "imprimir", default=False):
                return MovimientoCxcService.generar_pdf_consulta(request)
            result = MovimientoCxcService.consultar(request.user, request.query_params)
            return Response(result, status=status.HTTP_200_OK)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)


class MovimientoInfTotalClienteCxcView(APIView):
    permission_classes = MovimientoCxcView.permission_classes

    def get(self, request):
        try:
            if parse_bool_param(request.query_params, "excel", default=False):
                return MovimientoCxcExcelService.export_excel_total_cliente(request)
            return MovimientoCxcService.generar_pdf_total_cliente(request)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)


class MovimientoInfClienteFacturaCxcView(APIView):
    permission_classes = MovimientoCxcView.permission_classes

    def get(self, request):
        try:
            if parse_bool_param(request.query_params, "excel", default=False):
                return MovimientoCxcExcelService.export_excel_cliente_factura(request)
            return MovimientoCxcService.generar_pdf_cliente_factura(request)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)


class MovimientoInfRelacionTipoCxcView(APIView):
    permission_classes = MovimientoCxcView.permission_classes

    def get(self, request):
        try:
            if parse_bool_param(request.query_params, "excel", default=False):
                return MovimientoCxcExcelService.export_excel_relacion_tipo(request)
            return MovimientoCxcService.generar_pdf_relacion_tipo(request)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)
