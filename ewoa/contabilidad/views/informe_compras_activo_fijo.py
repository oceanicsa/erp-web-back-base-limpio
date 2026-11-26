"""Endpoint informe compras de activos fijos (JSON / PDF / Excel) — HU-AF-04."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_informe_compras_activo_fijo import (
    InformeComprasActivoFijoDatosInvalidosError,
    InformeComprasActivoFijoPermissionError,
)
from ewoa.contabilidad.services.informe_compras_activo_fijo_service import (
    InformeComprasActivoFijoService,
)
from ewoa.utils.permissions import get_dynamic_permissions


class InformeComprasActivoFijoView(APIView):
    """GET ``informe/compras-activo-fijo/?formato=json|pdf|excel``."""

    permission_error_class = InformeComprasActivoFijoPermissionError
    permission_classes = [
        get_dynamic_permissions(
            ["contabilidad.view_activofijodocumento"], methods=["GET"]
        )
    ]

    def get(self, request):
        try:
            formato = InformeComprasActivoFijoService.parse_formato(
                request.query_params
            )
            if formato == "pdf":
                return InformeComprasActivoFijoService.generar_pdf(request)
            if formato == "excel":
                return InformeComprasActivoFijoService.generar_excel(request)
            result = InformeComprasActivoFijoService.consultar(request)
            return Response(result, status=status.HTTP_200_OK)
        except (
            InformeComprasActivoFijoPermissionError,
            InformeComprasActivoFijoDatosInvalidosError,
            ContabilidadError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)
