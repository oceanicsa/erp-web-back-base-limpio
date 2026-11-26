from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.agenda.services.servicio_config_service import AgendaServicioConfigService


class AgendaServiciosView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({"items": AgendaServicioConfigService.listar()})

    def put(self, request):
        items = request.data.get("items", [])
        return Response({"items": AgendaServicioConfigService.batch_update(items)})
