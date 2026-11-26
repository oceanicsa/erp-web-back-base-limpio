from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.facturacion_qr.errors.errores_facturacion_qr import FacturacionQrError
from ewoa.facturacion_qr.services.facturacion_qr_config_service import (
    FacturacionQrConfigService,
)
from ewoa.facturacion_qr.services.facturacion_qr_token_service import (
    FacturacionQrTokenService,
)


class FacturacionQrConfigView(APIView):
    """
    GET  /api/facturacion-qr/config/
    PUT  /api/facturacion-qr/config/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        try:
            return Response(FacturacionQrConfigService.obtener())
        except FacturacionQrError as exc:
            return Response(exc.detail, status=exc.status_code)

    def put(self, request, *args, **kwargs):
        try:
            return Response(
                FacturacionQrConfigService.guardar(request.user, request.data)
            )
        except FacturacionQrError as exc:
            return Response(exc.detail, status=exc.status_code)

    def patch(self, request, *args, **kwargs):
        return self.put(request, *args, **kwargs)


class FacturacionQrAccesoView(APIView):
    """
    GET  /api/facturacion-qr/acceso/ — link y token para QR / copiar enlace
    POST /api/facturacion-qr/acceso/regenerar/ — nuevo token público
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        try:
            return Response(FacturacionQrTokenService.obtener_acceso(request.user))
        except FacturacionQrError as exc:
            return Response(exc.detail, status=exc.status_code)


class FacturacionQrAccesoRegenerarView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, *args, **kwargs):
        try:
            empresa_id = int(getattr(request.user, "empresa_id", 0) or 0)
            FacturacionQrTokenService.regenerate(empresa_id=empresa_id)
            return Response(FacturacionQrTokenService.obtener_acceso(request.user))
        except FacturacionQrError as exc:
            return Response(exc.detail, status=exc.status_code)
