"""API de sesiones y mensajes del agente de soporte."""

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ViewSet

from ewoa.ia.errors.errores_ia import IaError
from ewoa.soporte_ia.errors.errores_soporte_ia import SoporteIaCupoAgotadoError
from ewoa.soporte_ia.services.chat_service import SoporteIaChatService
from ewoa.soporte_ia.services.cupo_service import SoporteIaCupoService
from ewoa.utils.permissions import get_dynamic_permissions

_MENSAJE_MAX = 2000


class SoporteIaCupoView(APIView):
    permission_classes = [
        get_dynamic_permissions(
            ["soporte_ia.use_agente_soporte"],
            methods=["GET"],
        )
    ]

    def get(self, request):
        try:
            cupo = SoporteIaCupoService.estado(request.user)
            return Response(
                {
                    "data": {
                        "activo": cupo.activo,
                        "limite_mensual": cupo.limite_mensual,
                        "consumo_mes": cupo.consumo_mes,
                        "restante": cupo.restante,
                        "agotado": cupo.agotado,
                    }
                }
            )
        except IaError as exc:
            return Response(exc.detail, status=exc.status_code)


class SoporteIaConversacionViewSet(ViewSet):
    permission_classes = [
        get_dynamic_permissions(
            ["soporte_ia.use_agente_soporte"],
            methods=["GET", "POST"],
        )
    ]

    def list(self, request):
        try:
            sesion = SoporteIaChatService.obtener_o_crear_sesion(request.user)
            return Response(
                {
                    "data": {
                        "sesion_id": sesion.pk,
                        "mensajes": SoporteIaChatService.listar_mensajes(sesion),
                    }
                }
            )
        except IaError as exc:
            return Response(exc.detail, status=exc.status_code)

    def create(self, request):
        try:
            sesion = SoporteIaChatService.obtener_o_crear_sesion(request.user)
            return Response(
                {"data": {"sesion_id": sesion.pk}},
                status=status.HTTP_201_CREATED,
            )
        except IaError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(detail=False, methods=["post"], url_path="nueva")
    def nueva(self, request):
        try:
            sesion = SoporteIaChatService.crear_nueva_sesion(request.user)
            return Response(
                {"data": {"sesion_id": sesion.pk}},
                status=status.HTTP_201_CREATED,
            )
        except IaError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(detail=False, methods=["get"], url_path="historial")
    def historial(self, request):
        try:
            data = SoporteIaChatService.listar_historial(request.user)
            return Response({"data": data})
        except IaError as exc:
            return Response(exc.detail, status=exc.status_code)

    def retrieve(self, request, pk=None):
        try:
            from ewoa.soporte_ia.models.conversacion import SoporteIaConversacion

            sesion = SoporteIaConversacion.objects.get(
                pk=int(pk),
                usuario=request.user,
            )
            return Response(
                {
                    "data": {
                        "sesion_id": sesion.pk,
                        "mensajes": SoporteIaChatService.listar_mensajes(sesion),
                    }
                }
            )
        except SoporteIaConversacion.DoesNotExist:
            return Response(
                {"message": "Sesión no encontrada."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except IaError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(detail=True, methods=["post"], url_path="mensajes")
    def mensajes(self, request, pk=None):
        """POST /api/soporte-ia/sesiones/{id}/mensajes/"""
        try:
            from ewoa.soporte_ia.models.conversacion import SoporteIaConversacion

            mensaje = (request.data or {}).get("mensaje")
            if not isinstance(mensaje, str) or not mensaje.strip():
                return Response(
                    {
                        "message": "Escribe una pregunta.",
                        "errors": [
                            {
                                "code": "SOPORTE_IA_010",
                                "message": "mensaje es obligatorio.",
                                "field": "mensaje",
                            }
                        ],
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if len(mensaje) > _MENSAJE_MAX:
                return Response(
                    {"message": "El mensaje es demasiado largo."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            sesion = SoporteIaConversacion.objects.get(
                pk=int(pk),
                usuario=request.user,
            )
            data = SoporteIaChatService.procesar_mensaje(
                request.user,
                sesion,
                mensaje,
            )
            return Response({"message": "Respuesta", "data": data})
        except SoporteIaCupoAgotadoError as exc:
            return Response(exc.detail, status=exc.status_code)
        except IaError as exc:
            return Response(exc.detail, status=exc.status_code)
        except SoporteIaConversacion.DoesNotExist:
            return Response(
                {"message": "Sesión no encontrada."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except (ValueError, OSError) as exc:
            return Response(
                {
                    "message": "No se pudo procesar la pregunta.",
                    "errors": [
                        {
                            "code": "SOPORTE_IA_011",
                            "message": str(exc),
                            "field": "mensaje",
                        }
                    ],
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )
