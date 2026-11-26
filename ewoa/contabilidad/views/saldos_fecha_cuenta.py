"""Endpoint informe saldos por fecha y cuenta contable.

GET ``informe/saldos-fecha-cuenta/`` con ``formato=json|pdf|excel``.
"""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.common.errors.errores_tercero import TerceroError
from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_informe_saldos_fecha import (
    SaldosFechaPermissionError,
)
from ewoa.contabilidad.services.saldos_fecha_constants import FormatoSaldosFecha
from ewoa.contabilidad.services.saldos_fecha_cuenta_service import (
    SaldosFechaCuentaService,
)
from ewoa.contabilidad.services.saldos_fecha_excel_service import (
    SaldosFechaExcelService,
)
from ewoa.utils.permissions import get_dynamic_permissions


class SaldosFechaCuentaView(APIView):
    """Vista del informe saldos por fecha (JSON, PDF o Excel)."""

    permission_error_class = SaldosFechaPermissionError
    permission_classes = [
        get_dynamic_permissions(["contabilidad.view_documentoct"], methods=["GET"])
    ]

    def get(self, request):
        """Despacha según ``formato`` en query params."""
        try:
            formato = SaldosFechaCuentaService.parse_formato(request.query_params)
            if formato == FormatoSaldosFecha.PDF:
                return SaldosFechaCuentaService.generar_pdf(request)
            if formato == FormatoSaldosFecha.EXCEL:
                return SaldosFechaExcelService.export_excel(request)
            result = SaldosFechaCuentaService.consultar(
                request.user, request.query_params
            )
            return Response(result, status=status.HTTP_200_OK)
        except (ContabilidadError, SaldosFechaPermissionError) as exc:
            return Response(exc.detail, status=exc.status_code)
        except TerceroError as exc:
            return Response(exc.detail, status=exc.status_code)
