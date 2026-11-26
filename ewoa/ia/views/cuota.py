"""Estado del cupo mensual de consultas IA."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.ia.errors.errores_ia import IaError
from ewoa.ia.serializers.conversacion import IaQuotaSerializer
from ewoa.ia.services.access_service import IaAccessService
from ewoa.ia.services.quota_service import IaQuotaService
from ewoa.utils.permissions import get_dynamic_permissions


class IaQuotaView(APIView):
    permission_classes = [
        get_dynamic_permissions(["ia.use_agente_ia"], methods=["GET"])
    ]

    def get(self, request):
        try:
            IaAccessService.assert_puede_usar_agente(request.user)
            estado = IaQuotaService.obtener_estado(user=request.user)
            payload = {
                "habilitado": estado.habilitado,
                "limite_mensual": estado.limite_mensual,
                "consumo_periodo": estado.consumo_periodo,
                "disponibles": estado.disponibles,
                "bloqueado": estado.bloqueado,
                "mensaje": estado.mensaje,
                "vigencia_hasta": estado.vigencia_hasta,
                "fuente_limite": estado.fuente_limite,
            }
            serializer = IaQuotaSerializer(payload)
            return Response(
                {"message": "Cupo de consultas IA", "data": serializer.data},
                status=status.HTTP_200_OK,
            )
        except IaError as exc:
            return Response(exc.detail, status=exc.status_code)
