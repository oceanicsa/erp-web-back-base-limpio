"""
Vista SSO para el Portal de Conciliación Bancaria.

POST /api/auth/conciliacion-sso/
  – Requiere usuario autenticado con módulo Contabilidad activo.
  – Genera JWT y llama al Portal /auth/iniciar-sesion
    (body: token + apiBaseUrl + identidad; headers x-oc-*).
  – Retorna la URL a la que el front debe redirigir.

Respuesta 200:
    { "url": "https://conciliacion.oceanicsa.com/..." }
"""

from __future__ import annotations

import logging

from django.conf import settings
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.conciliacion.errors.errores_conciliacion import (
    ConciliacionSinModuloContabilidadError,
)
from ewoa.core.services.deployment_guards import admin_integration_habilitada
from ewoa.conciliacion.services.conciliacion_sso_service import (
    ConciliacionSsoError,
    iniciar_sso_conciliacion,
)
from ewoa.core.utils.plan_modulo import empresa_tiene_modulo_contabilidad

logger = logging.getLogger(__name__)


class ConciliacionSsoView(APIView):
    """
    POST  /api/auth/conciliacion-sso/

    Valida Contabilidad, firma JWT, inicia sesión en el Portal y retorna la URL.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not admin_integration_habilitada():
            return Response(
                {
                    "error": "Conciliación SaaS no disponible en esta instalación.",
                    "code": "ADMIN_INTEGRATION_DISABLED",
                },
                status=status.HTTP_404_NOT_FOUND,
            )
        user = request.user
        empresa = getattr(user, "empresa", None)

        if not empresa:
            return Response(
                {"detail": "El usuario no tiene una empresa asociada."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        empresa_id = getattr(empresa, "id", None) or getattr(user, "empresa_id", None)

        if not empresa_tiene_modulo_contabilidad(empresa_id):
            exc = ConciliacionSinModuloContabilidadError(
                "La empresa no tiene el módulo de Contabilidad habilitado. "
                "No es posible acceder al Portal de Conciliación."
            )
            return Response(exc.detail, status=exc.status_code)

        try:
            api_base_url = getattr(
                settings, "API_PUBLIC_URL", None
            ) or request.build_absolute_uri("/api/").rstrip("/")
            redirect_url = iniciar_sso_conciliacion(
                user, empresa, api_base_url=api_base_url
            )
        except ConciliacionSsoError as exc:
            logger.error(
                "Error SSO conciliación usuario_id=%s empresa_id=%s: %s",
                getattr(user, "id", None),
                empresa_id,
                exc,
            )
            code = getattr(exc, "status_code", status.HTTP_503_SERVICE_UNAVAILABLE)
            return Response(
                {"detail": str(exc)},
                status=code,
            )

        return Response({"url": redirect_url})
