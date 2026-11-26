"""API análisis IA sobre informes (HU informes)."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.ia.errors.errores_ia import IaError
from ewoa.ia.serializers.informe_insight import (
    IaInformeAnalisisRequestSerializer,
    IaInformeInsightSerializer,
)
from ewoa.ia.services.access_service import IaAccessService
from ewoa.ia.services.informe_insight_service import IaInformeInsightService
from ewoa.utils.permissions import get_dynamic_permissions


class IaInformeAnalisisView(APIView):
    """Genera retroalimentación y acciones sobre un informe ya mostrado."""

    permission_classes = [
        get_dynamic_permissions(["ia.use_agente_ia"], methods=["POST"])
    ]

    def post(self, request):
        try:
            serializer = IaInformeAnalisisRequestSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data
            result = IaInformeInsightService.generar_analisis(
                request=request,
                user=request.user,
                informe_codigo=data["informe_codigo"],
                informe_titulo=data["informe_titulo"],
                modulo_activo=data.get("modulo_activo"),
                filtros=data.get("filtros"),
                datos=data.get("datos"),
                filtros_resumen=data.get("filtros_resumen") or "",
            )
            insight_ser = IaInformeInsightSerializer(result["insight"])
            return Response(
                {
                    "message": "Análisis del informe generado",
                    "data": {
                        "insight": insight_ser.data,
                        "cupo": result["cupo"],
                    },
                },
                status=status.HTTP_201_CREATED,
            )
        except IaError as exc:
            return Response(exc.detail, status=exc.status_code)


class IaInformeInsightHistorialView(APIView):
    """Últimos insights del usuario (no consume cupo)."""

    permission_classes = [
        get_dynamic_permissions(["ia.use_agente_ia"], methods=["GET"])
    ]

    def get(self, request):
        try:
            IaAccessService.assert_puede_usar_agente(request.user)
            informe_codigo = (request.query_params.get("informe_codigo") or "").strip()
            items = IaInformeInsightService.listar_historial(
                user=request.user,
                informe_codigo=informe_codigo or None,
            )
            payload = [
                IaInformeInsightSerializer(
                    IaInformeInsightService.serializar_insight(item)
                ).data
                for item in items
            ]
            return Response(
                {
                    "message": "Historial de insights de informes",
                    "data": {"insights": payload},
                },
                status=status.HTTP_200_OK,
            )
        except IaError as exc:
            return Response(exc.detail, status=exc.status_code)
