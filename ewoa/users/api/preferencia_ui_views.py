from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ewoa.users.services import preferencia_ui_service as preferencia_service


class UsuarioPreferenciaUiViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]

    @action(
        detail=False,
        methods=["get", "put"],
        url_path=r"(?P<clave>[^/.]+)",
        url_name="clave",
    )
    def clave(self, request, clave=None):
        try:
            if request.method == "GET":
                data = preferencia_service.obtener_preferencia(request.user, clave)
                return Response(
                    {
                        "message": "Preferencia obtenida correctamente",
                        "data": data,
                    },
                    status=status.HTTP_200_OK,
                )

            valor = (
                request.data.get("valor") if isinstance(request.data, dict) else None
            )
            data = preferencia_service.guardar_preferencia(request.user, clave, valor)
            return Response(
                {
                    "message": "Preferencia guardada correctamente",
                    "data": data,
                },
                status=status.HTTP_200_OK,
            )
        except preferencia_service.PreferenciaUiError as exc:
            return Response(
                {
                    "message": str(exc),
                    "errors": [
                        {
                            "code": "PREF_UI_001",
                            "message": str(exc),
                            "solution": "Verifique clave y valor de la preferencia.",
                            "field": "valor",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
