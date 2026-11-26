"""
Vistas POST para los 6 endpoints de Consultas DIAN.

Cada view es delgada: deserializa body, delega al service, captura ContabilidadError.
"""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.services.consultas_dian_service import ConsultasDianService
from ewoa.utils.permissions import get_dynamic_permissions

_PERM_VIEW = get_dynamic_permissions(
    ["contabilidad.view_plandecuentas"], methods=["POST"]
)


class ConsultasDianRutView(APIView):
    permission_classes = [_PERM_VIEW]

    def post(self, request):
        try:
            result = ConsultasDianService.consultar_rut(request.user, request.data)
            return Response(result, status=status.HTTP_200_OK)
        except ContabilidadError as exc:
            return Response(exc.detail, status=exc.status_code)


class ConsultasDianFormulariosView(APIView):
    permission_classes = [_PERM_VIEW]

    def post(self, request):
        try:
            result = ConsultasDianService.consultar_formulario(
                request.user, request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except ContabilidadError as exc:
            return Response(exc.detail, status=exc.status_code)


class ConsultasDianReciboPagoView(APIView):
    permission_classes = [_PERM_VIEW]

    def post(self, request):
        try:
            result = ConsultasDianService.consultar_recibo_pago(
                request.user, request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except ContabilidadError as exc:
            return Response(exc.detail, status=exc.status_code)


class ConsultasDianRentaView(APIView):
    permission_classes = [_PERM_VIEW]

    def post(self, request):
        try:
            result = ConsultasDianService.consultar_renta(request.user, request.data)
            return Response(result, status=status.HTTP_200_OK)
        except ContabilidadError as exc:
            return Response(exc.detail, status=exc.status_code)


class ConsultasDianObligacionesView(APIView):
    permission_classes = [_PERM_VIEW]

    def post(self, request):
        try:
            result = ConsultasDianService.consultar_obligaciones(
                request.user, request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except ContabilidadError as exc:
            return Response(exc.detail, status=exc.status_code)


class ConsultasDianVencimientosView(APIView):
    permission_classes = [_PERM_VIEW]

    def post(self, request):
        try:
            result = ConsultasDianService.consultar_vencimientos(
                request.user, request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except ContabilidadError as exc:
            return Response(exc.detail, status=exc.status_code)
