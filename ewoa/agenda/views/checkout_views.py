from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.agenda.errors.errores_agenda import AgendaTokenInvalidoError
from ewoa.agenda.services.checkout_opciones_service import AgendaCheckoutOpcionesService


class AgendaCheckoutOpcionesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        buscar = request.query_params.get("buscar_ciudad", "")
        return Response(AgendaCheckoutOpcionesService.obtener(buscar))


class AgendaPublicCheckoutOpcionesView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, token: str):
        if not getattr(request, "agenda_public_empresa_id", None):
            raise AgendaTokenInvalidoError()
        buscar = request.query_params.get("buscar_ciudad", "")
        return Response(AgendaCheckoutOpcionesService.obtener(buscar))
