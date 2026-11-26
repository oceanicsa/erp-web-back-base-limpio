from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.agenda.serializers.config_serializers import AgendaConfigUpdateSerializer
from ewoa.agenda.services.config_service import AgendaConfigService
from ewoa.core.middleware import get_current_empresa


class AgendaConfigView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        config = AgendaConfigService.get_or_create()
        empresa = get_current_empresa()
        if empresa:
            AgendaConfigService.sync_token_index(empresa.id)
        return Response(AgendaConfigService.config_dict(config, user=request.user))

    def put(self, request):
        ser = AgendaConfigUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        config = AgendaConfigService.actualizar(dict(ser.validated_data))
        return Response(AgendaConfigService.config_dict(config, user=request.user))


class AgendaConfigLinkReservasView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(AgendaConfigService.link_reservas(request))


class AgendaConfigRegenerarTokenView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        config = AgendaConfigService.regenerar_token()
        return Response(
            {
                "token_reserva_publico": str(config.token_reserva_publico),
            }
        )
