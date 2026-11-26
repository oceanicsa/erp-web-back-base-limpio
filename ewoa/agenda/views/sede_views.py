from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.agenda.services.sede_service import AgendaSedeService


class AgendaSedesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        data = AgendaSedeService.listar()
        return Response({"bodegas": data, "sedes": data})

    def post(self, request):
        data = AgendaSedeService.crear(dict(request.data))
        return Response(data, status=status.HTTP_201_CREATED)


class AgendaSedeDetalleView(APIView):
    permission_classes = [IsAuthenticated]

    def put(self, request, pk: int):
        return Response(AgendaSedeService.actualizar(pk, dict(request.data)))

    def delete(self, request, pk: int):
        AgendaSedeService.eliminar(pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


class AgendaSedeHorarioView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk: int):
        return Response({"dias": AgendaSedeService.horario_get(pk)})

    def put(self, request, pk: int):
        dias = request.data.get("dias", request.data)
        return Response({"dias": AgendaSedeService.horario_put(pk, dias)})
