from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.pos.errors.errores_forma_pago_sugerida import PosFormaPagoSugeridaError
from ewoa.pos.services.forma_pago_recibo_sugerida_service import (
    FormaPagoReciboSugeridaService,
)


class FormaPagoReciboSugeridaView(APIView):
    """
    GET /api/pos/forma-pago-recibo-ingreso/?tercero=&tipo_recibo=ingreso|egreso
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            out = FormaPagoReciboSugeridaService.sugerir(
                request.user,
                request.query_params.get("tercero"),
                request.query_params.get("tipo_recibo"),
            )
            return Response(out, status=200)
        except PosFormaPagoSugeridaError as error:
            return Response(error.detail, status=error.status_code)
