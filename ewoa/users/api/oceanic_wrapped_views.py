from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ewoa.users.services import oceanic_wrapped_service as wrapped_service


def _respuesta_schema_pendiente(*, mutacion: bool = False):
    payload = {
        "message": "Oceanic Wrapped pendiente de migrate del tenant",
        "data": {"wrapped_mensual": None},
        "schema_pending": True,
    }
    if mutacion:
        return Response(payload, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    return Response(payload, status=status.HTTP_200_OK)


class OceanicWrappedViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=["GET"], url_path="me")
    def me(self, request):
        try:
            data = wrapped_service.get_estado_oceanic_wrapped(request.user)
        except wrapped_service.WrappedSchemaNotReady:
            return _respuesta_schema_pendiente()
        return Response(
            {"message": "Oceanic Wrapped obtenido", "data": data},
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["POST"], url_path="marcar-visto")
    def marcar_visto(self, request):
        entrega_id = request.data.get("entrega_id")
        if entrega_id is None:
            return Response(
                {"error": "entrega_id es obligatorio"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            entrega_pk = int(entrega_id)
        except (TypeError, ValueError):
            return Response(
                {"error": "entrega_id inválido"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            wrapped_service.marcar_visto(request.user, entrega_pk)
            data = wrapped_service.get_estado_oceanic_wrapped(request.user)
        except wrapped_service.WrappedSchemaNotReady:
            return _respuesta_schema_pendiente(mutacion=True)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        return Response(
            {"message": "Oceanic Wrapped marcado como visto", "data": data},
            status=status.HTTP_200_OK,
        )
