"""Endpoint informe de gastos (JSON / PDF / Excel) — HU-03."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.inventory.errors.errores_gasto import GastoCatalogoError
from ewoa.inventory.errors.errores_informe_gastos import (
    InformeGastosDatosInvalidosError,
    InformeGastosPermissionError,
)
from ewoa.inventory.services.informe_gastos_service import InformeGastosService
from ewoa.utils.permissions import get_dynamic_permissions


class InformeGastosView(APIView):
    """GET ``informe-gastos/?formato=json|pdf|excel``."""

    permission_error_class = InformeGastosPermissionError
    permission_classes = [
        get_dynamic_permissions(
            ["inventory.view_gastodocumento"],
            methods=["GET"],
        )
    ]

    def get(self, request):
        try:
            formato = InformeGastosService.parse_formato(request.query_params)
            if formato == "pdf":
                return InformeGastosService.generar_pdf(request)
            if formato == "excel":
                return InformeGastosService.generar_excel(request)
            result = InformeGastosService.consultar(request)
            return Response(result, status=status.HTTP_200_OK)
        except (
            InformeGastosPermissionError,
            InformeGastosDatosInvalidosError,
            GastoCatalogoError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)
