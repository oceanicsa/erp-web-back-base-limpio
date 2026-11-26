"""API de configuración OceanicIA (contexto de negocio y usuarios habilitados)."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.ia.errors.errores_ia import IaError
from ewoa.ia.serializers.configuracion import (
    IaConfiguracionReadSerializer,
    IaConfiguracionUpdateSerializer,
)
from ewoa.ia.services.configuracion_service import IaConfiguracionService
from ewoa.utils.permissions import get_dynamic_permissions


class IaConfiguracionView(APIView):
    permission_classes = [
        get_dynamic_permissions(
            ["ia.manage_configuracion"],
            methods=["GET", "PATCH"],
        )
    ]

    def get(self, request):
        try:
            empresa_id = getattr(request.user, "empresa_id", None)
            payload = IaConfiguracionService.obtener_para_admin(empresa_id=empresa_id)
            serializer = IaConfiguracionReadSerializer(payload)
            return Response(
                {"message": "Configuración OceanicIA", "data": serializer.data},
                status=status.HTTP_200_OK,
            )
        except IaError as exc:
            return Response(exc.detail, status=exc.status_code)

    def patch(self, request):
        try:
            serializer = IaConfiguracionUpdateSerializer(
                data=request.data,
                partial=True,
            )
            serializer.is_valid(raise_exception=True)
            empresa_id = getattr(request.user, "empresa_id", None)
            payload = IaConfiguracionService.actualizar_para_admin(
                empresa_id=empresa_id,
                data=serializer.validated_data,
            )
            read_serializer = IaConfiguracionReadSerializer(payload)
            return Response(
                {
                    "message": "Configuración OceanicIA actualizada",
                    "data": read_serializer.data,
                },
                status=status.HTTP_200_OK,
            )
        except IaError as exc:
            return Response(exc.detail, status=exc.status_code)
