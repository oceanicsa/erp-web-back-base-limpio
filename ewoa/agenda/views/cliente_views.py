from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.agenda.services.tercero_agenda_service import AgendaTerceroService


class AgendaClientePorDocumentoView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        documento = request.query_params.get("documento", "")
        tercero = AgendaTerceroService.buscar_por_documento(documento)
        return Response(AgendaTerceroService.resumen_cliente(tercero, documento))
