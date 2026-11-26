"""
Onboarding post-alta: elección plan gratuito vs suscripción.
"""

import logging

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.services.admin_api_client import (
    confirmar_onboarding_plan_gratuito,
    registrar_onboarding_plan_suscribir,
)
from ewoa.core.services.plan_admin_service import get_plan_suscripcion_from_admin
from ewoa.core.services.plan_session import sync_user_plan_session
from ewoa.core.utils.empresa_usuario import empresa_id_desde_request

logger = logging.getLogger(__name__)


class EmpresaOnboardingPlanGratuitoView(APIView):
    """
    POST /api/empresa/onboarding-plan/gratuito/ Asigna plan de prueba y cierra el modal
    de onboarding.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        empresa_id = empresa_id_desde_request(request)
        if empresa_id is None:
            return Response(
                {"detail": "El usuario no tiene empresa asociada."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        empresa_data = get_plan_suscripcion_from_admin(empresa_id)
        if empresa_data and empresa_data.get("plan_onboarding_resuelto"):
            sync_user_plan_session(request, empresa_data)
            return Response(
                {"ok": True, "already_resolved": True},
                status=status.HTTP_200_OK,
            )

        resultado = confirmar_onboarding_plan_gratuito(empresa_id)
        if resultado == "ok":
            empresa_actualizada = get_plan_suscripcion_from_admin(empresa_id)
            if empresa_actualizada:
                sync_user_plan_session(request, empresa_actualizada)
            return Response({"ok": True}, status=status.HTTP_200_OK)
        if resultado == "no_hay_plan_prueba":
            return Response(
                {
                    "detail": (
                        "No hay plan gratuito configurado. "
                        "Contacte al administrador o elija un plan de pago."
                    ),
                    "code": "no_hay_plan_gratuito",
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        if resultado == "ya_tiene":
            # Compat admin antiguo: plan activo sin flag resuelto → solo marcar onboarding.
            registrar_onboarding_plan_suscribir(empresa_id)
            empresa_actualizada = get_plan_suscripcion_from_admin(empresa_id)
            if empresa_actualizada:
                sync_user_plan_session(request, empresa_actualizada)
            return Response({"ok": True}, status=status.HTTP_200_OK)
        if resultado == "empresa_no_encontrada":
            return Response(
                {"detail": "Empresa no encontrada en el sistema de suscripción."},
                status=status.HTTP_404_NOT_FOUND,
            )
        logger.warning(
            "Onboarding plan gratuito falló para empresa_id=%s resultado=%s",
            empresa_id,
            resultado,
        )
        return Response(
            {"detail": "No se pudo confirmar el plan gratuito."},
            status=status.HTTP_502_BAD_GATEWAY,
        )


class EmpresaOnboardingPlanSuscribirView(APIView):
    """
    POST /api/empresa/onboarding-plan/suscribir/ Marca resuelto el onboarding; el
    usuario continúa en exploración de planes.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        empresa_id = empresa_id_desde_request(request)
        if empresa_id is None:
            return Response(
                {"detail": "El usuario no tiene empresa asociada."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        empresa_data = get_plan_suscripcion_from_admin(empresa_id)
        if empresa_data and empresa_data.get("plan_onboarding_resuelto"):
            sync_user_plan_session(request, empresa_data)
            return Response(
                {"ok": True, "already_resolved": True},
                status=status.HTTP_200_OK,
            )

        resultado = registrar_onboarding_plan_suscribir(empresa_id)
        if resultado == "ok":
            empresa_actualizada = get_plan_suscripcion_from_admin(empresa_id)
            if empresa_actualizada:
                sync_user_plan_session(request, empresa_actualizada)
            return Response({"ok": True}, status=status.HTTP_200_OK)
        if resultado == "empresa_no_encontrada":
            return Response(
                {"detail": "Empresa no encontrada en el sistema de suscripción."},
                status=status.HTTP_404_NOT_FOUND,
            )
        logger.warning(
            "Onboarding plan suscribir falló para empresa_id=%s resultado=%s",
            empresa_id,
            resultado,
        )
        return Response(
            {"detail": "No se pudo registrar la elección de suscripción."},
            status=status.HTTP_502_BAD_GATEWAY,
        )
