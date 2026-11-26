"""API staff: Portal Pagos / Wompi por empresa."""

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.pos_qr.errors.errores_pasarela_wompi import PasarelaWompiError
from ewoa.pos_qr.services.pasarela_wompi_config_service import (
    PasarelaWompiConfigService,
)


class PasarelaWompiConfigView(APIView):
    """
    GET  /api/qr/pasarela-wompi/
    PUT  /api/qr/pasarela-wompi/  — guarda y valida contra Wompi
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        try:
            result = PasarelaWompiConfigService.obtener_config(
                request.user, request=request
            )
            return Response(result)
        except PasarelaWompiError as exc:
            return Response(exc.detail, status=exc.status_code)

    def put(self, request, *args, **kwargs):
        try:
            result = PasarelaWompiConfigService.guardar_config(
                request.user, request.data, request=request
            )
            return Response(result)
        except PasarelaWompiError as exc:
            return Response(exc.detail, status=exc.status_code)

    def patch(self, request, *args, **kwargs):
        return self.put(request, *args, **kwargs)
