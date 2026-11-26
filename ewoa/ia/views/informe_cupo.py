"""Cupo mensual análisis IA sobre informes (independiente OceanicIA)."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.ia.errors.errores_ia import IaError
from ewoa.ia.services.informe_ia_quota_service import InformeIaQuotaService
from ewoa.ia.services.informe_insight_service import IaInformeInsightService
from ewoa.utils.permissions import get_dynamic_permissions


class IaInformeCupoView(APIView):
    permission_classes = [
        get_dynamic_permissions(["ia.use_agente_ia"], methods=["GET"])
    ]

    def get(self, request):
        try:
            estado = InformeIaQuotaService.obtener_estado(user=request.user)
            payload = IaInformeInsightService._serializar_cupo(estado)
            payload["habilitado"] = estado.habilitado
            return Response(
                {
                    "message": "Cupo análisis IA sobre informes",
                    "data": payload,
                },
                status=status.HTTP_200_OK,
            )
        except IaError as exc:
            return Response(exc.detail, status=exc.status_code)
