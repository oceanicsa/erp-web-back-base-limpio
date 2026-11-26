from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ewoa.users.api.proposito_serializers import (
    PropositoGuardarRespuestaSerializer,
    PropositoMarcarVistoSerializer,
)
from ewoa.users.services import proposito_semanal_service as proposito_service


def _respuesta_schema_pendiente(*, mutacion: bool = False):
    payload = {
        "message": "Proposito semanal pendiente de migrate del tenant",
        "data": {
            "tip_semanal": None,
            "pregunta_reflexiva": None,
            "tips_guardados": [],
            "respuestas_guardadas": [],
        },
        "schema_pending": True,
    }
    if mutacion:
        return Response(payload, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    return Response(payload, status=status.HTTP_200_OK)


class PropositoSemanalViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=["GET"], url_path="me")
    def me(self, request):
        try:
            data = proposito_service.get_estado_proposito_semanal(request.user)
        except proposito_service.PropositoSchemaNotReady:
            return _respuesta_schema_pendiente()
        return Response(
            {"message": "Proposito semanal obtenido", "data": data},
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["POST"], url_path="marcar-visto")
    def marcar_visto(self, request):
        serializer = PropositoMarcarVistoSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        entrega_pk = serializer.validated_data["entrega_id"]
        try:
            proposito_service.marcar_visto(request.user, entrega_pk)
            data = proposito_service.get_estado_proposito_semanal(request.user)
        except proposito_service.PropositoSchemaNotReady:
            return _respuesta_schema_pendiente(mutacion=True)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        return Response(
            {"message": "Contenido marcado como visto", "data": data},
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["POST"], url_path="guardar-respuesta")
    def guardar_respuesta(self, request):
        serializer = PropositoGuardarRespuestaSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        entrega_pk = serializer.validated_data["entrega_id"]
        respuesta = serializer.validated_data["respuesta"]
        try:
            proposito_service.guardar_respuesta_reflexiva(
                request.user, entrega_pk, respuesta
            )
            data = proposito_service.get_estado_proposito_semanal(request.user)
        except proposito_service.PropositoSchemaNotReady:
            return _respuesta_schema_pendiente(mutacion=True)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        return Response(
            {"message": "Respuesta guardada", "data": data},
            status=status.HTTP_200_OK,
        )
