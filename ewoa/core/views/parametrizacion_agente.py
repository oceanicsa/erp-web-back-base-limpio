"""API del agente de parametrización inicial."""

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.services.parametrizacion_agente.orquestador import (
    ParametrizacionAgenteOrquestador,
)


class ParametrizacionAgenteSesionView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if _consulta_sin_crear(request):
            data = ParametrizacionAgenteOrquestador().consultar_en_curso(
                request.user
            )
            return Response({"data": data}, status=status.HTTP_200_OK)
        data = ParametrizacionAgenteOrquestador().obtener_vista(
            request.user, request
        )
        return Response({"data": data}, status=status.HTTP_200_OK)


def _consulta_sin_crear(request) -> bool:
    crudo = str(request.query_params.get("crear", "0")).lower()
    return crudo in {"0", "false", "no"}


_MENSAJE_MAX = 2000


class ParametrizacionAgenteMensajeView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        mensaje = (request.data or {}).get("mensaje")
        if not isinstance(mensaje, str) or not mensaje.strip():
            return Response(
                {
                    "message": "Escribe un mensaje para continuar.",
                    "errors": [
                        {
                            "code": "PARAMAG_001",
                            "message": "mensaje es obligatorio.",
                            "field": "mensaje",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(mensaje) > _MENSAJE_MAX:
            return Response(
                {
                    "message": "El mensaje es demasiado largo.",
                    "errors": [
                        {
                            "code": "PARAMAG_003",
                            "message": (
                                f"mensaje no puede superar {_MENSAJE_MAX} "
                                "caracteres."
                            ),
                            "field": "mensaje",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        data = ParametrizacionAgenteOrquestador().procesar_mensaje(
            request.user, request, mensaje
        )
        return Response({"data": data}, status=status.HTTP_200_OK)


class ParametrizacionAgenteConfirmarView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        aceptar = (request.data or {}).get("aceptar")
        if not isinstance(aceptar, bool):
            return Response(
                {
                    "message": "aceptar debe ser true o false.",
                    "errors": [
                        {
                            "code": "PARAMAG_002",
                            "message": "aceptar es obligatorio y booleano.",
                            "field": "aceptar",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        data = ParametrizacionAgenteOrquestador().confirmar(
            request.user, request, aceptar
        )
        return Response({"data": data}, status=status.HTTP_200_OK)


class ParametrizacionAgenteFinalizarView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        data = ParametrizacionAgenteOrquestador().finalizar(request.user, request)
        return Response({"data": data}, status=status.HTTP_200_OK)
