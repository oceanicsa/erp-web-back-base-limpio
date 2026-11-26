from datetime import date

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.agenda.constants import CitaOrigenChoices
from ewoa.agenda.serializers.cita_serializers import (
    CitaSerializer,
    CrearCitaSerializer,
    ReprogramarCitaSerializer,
)
from ewoa.agenda.services.cita_service import AgendaCitaService
from ewoa.agenda.utils import (
    bodega_id_desde_params,
    disponibilidad_fechas_response,
    disponibilidad_slots_response,
)


class AgendaDisponibilidadFechasView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return disponibilidad_fechas_response(request.query_params)


class AgendaDisponibilidadSlotsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        excluir = request.query_params.get("excluir_cita_id")
        return disponibilidad_slots_response(
            request.query_params,
            excluir_cita_id=int(excluir) if excluir else None,
        )


class AgendaCitasResumenDiaView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        fecha = request.query_params.get("fecha")
        bid = bodega_id_desde_params(request.query_params)
        return Response(
            AgendaCitaService.resumen_dia(
                fecha or date.today().isoformat(),
                bid,
            )
        )


class AgendaCitasView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = AgendaCitaService.listar(request.query_params)
        return Response(CitaSerializer(qs, many=True).data)

    def post(self, request):
        ser = CrearCitaSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        resultado = AgendaCitaService.crear(
            user=request.user,
            origen=CitaOrigenChoices.AGENDA,
            **dict(data),
        )
        return Response(
            {
                "cita": CitaSerializer(resultado["cita"]).data,
                "cliente_encontrado": resultado["cliente_encontrado"],
            },
            status=status.HTTP_201_CREATED,
        )


class AgendaCitaDetalleView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk: int):
        det = AgendaCitaService.detalle(pk)
        return Response(
            {
                "cita": CitaSerializer(det["cita"]).data,
                "cliente_encontrado": det["cliente_encontrado"],
            }
        )

    def patch(self, request, pk: int):
        nota = request.data.get("nota", "")
        cita = AgendaCitaService.actualizar_nota(pk, nota)
        return Response(CitaSerializer(cita).data)


class AgendaCitaReprogramarView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk: int):
        ser = ReprogramarCitaSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        cita = AgendaCitaService.reprogramar(
            pk,
            inicio=data["inicio"],
            vendedor_id=data.get("vendedor_id"),
            user=request.user,
        )
        return Response(CitaSerializer(cita).data)


class AgendaCitaPayloadPosView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk: int):
        payload = AgendaCitaService.payload_pos(pk)
        return Response(payload)


class AgendaCitaLlegoView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk: int):
        cita = AgendaCitaService.marcar_en_atencion(pk)
        return Response(CitaSerializer(cita).data)


class AgendaCitaNoAsistioView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk: int):
        cita = AgendaCitaService.marcar_no_asistio(pk)
        return Response(CitaSerializer(cita).data)


class AgendaCitaCancelarView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk: int):
        cita = AgendaCitaService.cancelar(pk)
        return Response(CitaSerializer(cita).data)


class AgendaCitaMarcarAtendidaView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk: int):
        cita = AgendaCitaService.marcar_atendida(pk)
        return Response(CitaSerializer(cita).data)


class AgendaCitaMarcarPagadaView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk: int):
        cita = AgendaCitaService.marcar_pagada(pk, request.data["documento_id"])
        return Response(CitaSerializer(cita).data)
