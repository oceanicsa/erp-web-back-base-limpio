"""API de sesiones de chat y envío de mensajes."""

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.ia.errors.errores_ia import IaError
from ewoa.ia.serializers.conversacion import (
    IaConversacionCreateSerializer,
    IaConversacionListSerializer,
    IaConversacionReadSerializer,
    IaEnviarMensajeSerializer,
)
from ewoa.ia.services.access_service import IaAccessService
from ewoa.ia.services.chat_orchestrator_service import IaChatOrchestratorService
from ewoa.ia.services.session_service import IaSessionService
from ewoa.utils.permissions import get_dynamic_permissions


class IaConversacionViewSet(viewsets.ViewSet):
    """
    Sesiones de chat OceanicIA.

    - GET list / POST create / GET retrieve / DELETE destroy
    - POST {id}/mensajes/ enviar pregunta
    """

    pagination_class = CustomPageNumberPagination
    permission_classes = [
        get_dynamic_permissions(
            ["ia.use_agente_ia"],
            methods=["GET", "POST", "DELETE"],
        )
    ]

    def list(self, request):
        try:
            IaAccessService.assert_puede_usar_agente(request.user)
            conversaciones = IaSessionService.listar_conversaciones(request.user)
            paginator = self.pagination_class()
            page = paginator.paginate_queryset(conversaciones, request)
            serializer = IaConversacionListSerializer(page, many=True)
            return paginator.get_paginated_response(serializer.data)
        except IaError as exc:
            return Response(exc.detail, status=exc.status_code)

    def create(self, request):
        try:
            IaAccessService.assert_puede_usar_agente(request.user)
            serializer = IaConversacionCreateSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            result = IaSessionService.crear_conversacion(
                request.user,
                modulo_activo=serializer.validated_data.get("modulo_activo"),
                titulo=serializer.validated_data.get("titulo", ""),
            )
            return Response(result, status=status.HTTP_201_CREATED)
        except IaError as exc:
            return Response(exc.detail, status=exc.status_code)

    def retrieve(self, request, pk=None):
        try:
            IaAccessService.assert_puede_usar_agente(request.user)
            conversacion = IaSessionService.obtener_conversacion(
                request.user, IaSessionService.parse_conversacion_id(pk)
            )
            data = IaConversacionReadSerializer(conversacion).data
            return Response(
                {"message": "Conversación", "data": data}, status=status.HTTP_200_OK
            )
        except IaError as exc:
            return Response(exc.detail, status=exc.status_code)

    def destroy(self, request, pk=None):
        try:
            IaAccessService.assert_puede_usar_agente(request.user)
            result = IaSessionService.eliminar_conversacion(
                request.user, IaSessionService.parse_conversacion_id(pk)
            )
            return Response(result, status=status.HTTP_200_OK)
        except IaError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(
        detail=True,
        methods=["post"],
        url_path="mensajes",
        permission_classes=[
            get_dynamic_permissions(["ia.use_agente_ia"], methods=["POST"])
        ],
    )
    def mensajes(self, request, pk=None):
        try:
            serializer = IaEnviarMensajeSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            result = IaChatOrchestratorService.procesar_mensaje(
                request.user,
                IaSessionService.parse_conversacion_id(pk),
                pregunta=serializer.validated_data["pregunta"],
                confirmar_sql=serializer.validated_data.get("confirmar_sql", False),
                sql_propuesto=serializer.validated_data.get("sql_propuesto", ""),
                confirmar_accion=serializer.validated_data.get(
                    "confirmar_accion", False
                ),
                accion_propuesta=serializer.validated_data.get("accion_propuesta")
                or {},
            )
            return Response(result, status=status.HTTP_200_OK)
        except IaError as exc:
            return Response(exc.detail, status=exc.status_code)
