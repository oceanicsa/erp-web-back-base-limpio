"""Endpoint del informe auxiliar contable."""

from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.common.errors.errores_centro_costo import CentroCostoNotFoundError
from ewoa.common.errors.errores_tercero import TerceroNotFoundError
from ewoa.contabilidad.errors.errores_contabilidad import (
    ContabilidadError,
    PlanDeCuentasNoEncontradaError,
)
from ewoa.contabilidad.errors.errores_informe_auxiliar_contable import (
    AuxiliarContablePermissionError,
)
from ewoa.contabilidad.services.auxiliar_contable_excel_service import (
    AuxiliarContableExcelService,
)
from ewoa.contabilidad.services.auxiliar_contable_service import AuxiliarContableService
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import parse_bool_param


class AuxiliarContableView(APIView):
    """
    GET ``/api/contabilidad/informe/auxiliar-contable/``

    - Por defecto: JSON con la estructura del informe.
    - ``imprimir=true``: PDF.
    - ``excel=true``: Excel (.xlsx).
    """

    permission_classes = [
        get_dynamic_permissions(["contabilidad.view_documentoct"], methods=["GET"])
    ]

    def get(self, request):
        try:
            if parse_bool_param(request.query_params, "excel", default=False):
                return AuxiliarContableExcelService.export_excel(request)
            if parse_bool_param(request.query_params, "imprimir", default=False):
                return AuxiliarContableService.generar_pdf(request)
            datos = AuxiliarContableService.consultar(request)
            return Response(datos)
        except (
            AuxiliarContablePermissionError,
            ContabilidadError,
            PlanDeCuentasNoEncontradaError,
            TerceroNotFoundError,
            CentroCostoNotFoundError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)
