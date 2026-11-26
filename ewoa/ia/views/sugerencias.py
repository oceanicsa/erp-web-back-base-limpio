"""Preguntas frecuentes sugeridas por módulo (HU-005)."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.ia.errors.errores_ia import IaError
from ewoa.ia.models import IaModuloActivo
from ewoa.ia.services.access_service import IaAccessService
from ewoa.utils.permissions import get_dynamic_permissions

_SUGERENCIAS_BASE = [
    "¿Cuáles son mis 3 productos más rentables?",
    "¿Cuáles son mis ventas y recaudos hoy?",
]

_SUGERENCIAS_POR_MODULO = {
    IaModuloActivo.POS: [
        "¿Cuáles son mis ventas y recaudos hoy?",
        "Resumen de ventas del día en POS",
    ],
    IaModuloActivo.INVENTARIO: [
        "¿Qué productos tienen bajo stock?",
        "Top productos más vendidos del mes",
    ],
    IaModuloActivo.CXC: [
        "¿Cuál es la cartera por edades?",
        "Clientes con mayor saldo pendiente",
    ],
}


class IaSugerenciasView(APIView):
    permission_classes = [
        get_dynamic_permissions(["ia.use_agente_ia"], methods=["GET"])
    ]

    def get(self, request):
        try:
            IaAccessService.assert_puede_usar_agente(request.user)
            modulo = request.query_params.get("modulo_activo", IaModuloActivo.GENERAL)
            sugerencias = list(_SUGERENCIAS_BASE)
            extras = _SUGERENCIAS_POR_MODULO.get(modulo, [])
            for item in extras:
                if item not in sugerencias:
                    sugerencias.append(item)
            return Response(
                {
                    "message": "Sugerencias de consulta",
                    "data": {"modulo_activo": modulo, "sugerencias": sugerencias},
                },
                status=status.HTTP_200_OK,
            )
        except IaError as exc:
            return Response(exc.detail, status=exc.status_code)
