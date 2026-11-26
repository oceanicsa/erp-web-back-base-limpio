"""Endpoint balance de prueba (JSON / PDF / Excel)."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.common.errors.errores_periodo import PeriodoNotFoundError
from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_informe_balance_prueba import (
    BalancePruebaDatoRequeridoError,
    BalancePruebaDatosInvalidosError,
    BalancePruebaPermissionError,
)
from ewoa.contabilidad.services.balance_prueba_excel_service import (
    BalancePruebaExcelService,
)
from ewoa.contabilidad.services.balance_prueba_service import BalancePruebaService
from ewoa.utils.request_parsers import parse_bool_param


class BalancePruebaView(APIView):
    def get(self, request):
        try:
            if parse_bool_param(request.query_params, "excel", default=False):
                return BalancePruebaExcelService.export_excel(request)
            if parse_bool_param(request.query_params, "imprimir", default=False):
                return BalancePruebaService.generar_pdf(request)
            result = BalancePruebaService.consultar(request.user, request.query_params)
            return Response(result, status=status.HTTP_200_OK)
        except (
            BalancePruebaPermissionError,
            BalancePruebaDatoRequeridoError,
            BalancePruebaDatosInvalidosError,
            PeriodoNotFoundError,
            ContabilidadError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)
