"""Endpoint para informe de cartera por edades (PDF o Excel)."""

from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.services.cartera_edades_cxc_excel_service import (
    CarteraEdadesCxcExcelService,
)
from ewoa.cxc.services.cartera_edades_cxc_service import CarteraEdadesCxcService
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import parse_bool_param


class CarteraEdadesCxcView(APIView):
    """
    GET ``/api/cxc/informe/cartera-edades/``

    Por defecto devuelve **PDF**. Con ``excel=true`` devuelve **Excel** (.xlsx),
    mismos filtros que el PDF (fecha_corte, presentacion, etc.).
    """

    permission_classes = [
        get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
    ]

    def get(self, request):
        try:
            if parse_bool_param(request.query_params, "excel", default=False):
                return CarteraEdadesCxcExcelService.export_excel(request)
            return CarteraEdadesCxcService.generar_pdf(request)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)
