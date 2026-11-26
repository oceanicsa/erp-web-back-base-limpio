"""
API cola por revisar — detalle, reintento y cierre.
"""

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_contabilidad_metodo_ia import (
    ContabilidadMetodoIaDatosInvalidosError,
    ContabilidadMetodoIaPermissionError,
)
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.services.contabilidad_ia_por_revisar_acciones_service import (
    ContabilidadIaPorRevisarAccionesService,
)

_ERRORES_CONTABILIDAD = (
    ContabilidadMetodoIaPermissionError,
    ContabilidadMetodoIaDatosInvalidosError,
    ContabilidadError,
)


def _response_regla_error(exc: ContabilizarDocumentoReglaError) -> Response:
    return Response(
        {"errors": [{"code": exc.code, "message": exc.message}]},
        status=status.HTTP_400_BAD_REQUEST,
    )


class ContabilidadIaPorRevisarDetalleView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, documento_id: int):
        origen = request.query_params.get("origen", "inventario")
        try:
            data = ContabilidadIaPorRevisarAccionesService.detalle(
                request.user,
                documento_id,
                origen=origen,
            )
        except ContabilizarDocumentoReglaError as exc:
            return _response_regla_error(exc)
        except _ERRORES_CONTABILIDAD as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(data, status=status.HTTP_200_OK)


class ContabilidadIaPorRevisarReintentarView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, documento_id: int):
        origen = request.query_params.get("origen", "inventario")
        try:
            data = ContabilidadIaPorRevisarAccionesService.reintentar(
                request.user,
                documento_id,
                origen=origen,
            )
        except ContabilizarDocumentoReglaError as exc:
            return _response_regla_error(exc)
        except _ERRORES_CONTABILIDAD as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(data, status=status.HTTP_200_OK)


class ContabilidadIaPorRevisarResolverView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, documento_id: int):
        origen = request.query_params.get("origen", "inventario")
        try:
            data = ContabilidadIaPorRevisarAccionesService.marcar_resuelto(
                request.user,
                documento_id,
                origen=origen,
            )
        except ContabilizarDocumentoReglaError as exc:
            return _response_regla_error(exc)
        except _ERRORES_CONTABILIDAD as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(data, status=status.HTTP_200_OK)
