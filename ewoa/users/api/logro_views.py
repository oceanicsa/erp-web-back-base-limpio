from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ewoa.users.services import logro_service


def _respuesta_schema_pendiente(*, mutacion: bool = False):
    payload = {
        "message": "Logros Oceanic pendientes de migrate del tenant",
        "data": {
            "logros": [],
            "pending_celebration": None,
            "primera_venta_modal": None,
            "aniversario_pendiente": None,
            "racha_ventas": {
                "contador_actual": 0,
                "meta": 10,
                "faltan": 10,
                "insignia_desbloqueada": False,
                "completada_reciente": False,
                "rachas_completadas": 0,
            },
        },
        "schema_pending": True,
    }
    if mutacion:
        return Response(payload, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    return Response(payload, status=status.HTTP_200_OK)


class LogroOceanicViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=["GET"], url_path="me")
    def me(self, request):
        try:
            data = logro_service.list_logros(request.user)
        except logro_service.LogroSchemaNotReady:
            return _respuesta_schema_pendiente()
        return Response(
            {
                "message": "Logros obtenidos correctamente",
                "data": data,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["POST"], url_path="marcar-modal-visto")
    def marcar_modal_visto(self, request):
        codigo = request.data.get("codigo")
        if not codigo or not isinstance(codigo, str):
            return Response(
                {"error": "El campo codigo es obligatorio"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            logro_service.marcar_modal_visto(request.user, codigo.strip())
            data = logro_service.list_logros(request.user)
        except logro_service.LogroSchemaNotReady:
            return _respuesta_schema_pendiente(mutacion=True)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "message": "Modal de logro marcado como visto",
                "data": data,
            },
            status=status.HTTP_200_OK,
        )
