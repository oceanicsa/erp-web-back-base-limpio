"""Endpoint para informe de obligaciones por edades CxP."""

from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.services.cuentas_por_pagar_edades_excel_service import (
    CuentasPorPagarEdadesExcelService,
)
from ewoa.cxp.services.cuentas_por_pagar_edades_service import (
    CuentasPorPagarEdadesService,
)
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import parse_bool_param


class CuentasPorPagarEdadesView(APIView):
    permission_classes = [
        get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
    ]

    def get(self, request):
        try:
            if parse_bool_param(request.query_params, "excel", default=False):
                return CuentasPorPagarEdadesExcelService.export_excel(request)
            return CuentasPorPagarEdadesService.generar_pdf(request)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)
