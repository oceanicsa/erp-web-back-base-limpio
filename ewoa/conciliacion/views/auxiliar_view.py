"""
Vista: Auxiliar Contable para el Portal de Conciliación.

GET /api/conciliacion/auxiliar/
GET /api/contabilidad/auxiliar/  (alias spec)

Parámetros query:
    empresaId     (Integer, requerido)
    fechaInicial  (YYYY-MM-DD, requerido)
    fechaFinal    (YYYY-MM-DD, requerido)

Autenticación: JWT Bearer (portal) o sesión ERP.
Restricción: empresa debe tener módulo Contabilidad activo.

Respuesta 200:
    {
      "data": "<base64_encoded_json>",
      "saldo_inicial": [{"cuenta": "111005", "saldo": 1500000.0, "saldo_inicial": 1500000.0, "saldo_final": 1750000.0}],
      "saldo_final": [{"cuenta": "111005", "saldo": 1750000.0, "saldo_final": 1750000.0}]
    }
"""

from __future__ import annotations

import logging
import time

from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.conciliacion.authentication import ConciliacionJWTAuthentication
from ewoa.conciliacion.errors.errores_conciliacion import ConciliacionError
from ewoa.conciliacion.services.auxiliar_service import consultar_auxiliar_portal
from ewoa.conciliacion.utils.validacion import (
    obtener_empresa_id_usuario,
    registrar_auditoria_conciliacion,
    resolver_empresa_conciliacion,
)
from ewoa.core.utils.plan_modulo import empresa_tiene_modulo_contabilidad

logger = logging.getLogger(__name__)


class ConciliacionAuxiliarView(APIView):
    """Devuelve el auxiliar contable codificado en base64 para el portal."""

    permission_classes = [IsAuthenticated]
    authentication_classes = [
        ConciliacionJWTAuthentication,
        SessionAuthentication,
    ]

    def get(self, request):
        inicio = time.monotonic()
        user = request.user
        empresa_id = obtener_empresa_id_usuario(user)
        endpoint = request.path

        try:
            empresa_id = resolver_empresa_conciliacion(
                request,
                requerir_empresa_id_param=True,
                verificar_modulo_fn=empresa_tiene_modulo_contabilidad,
            )
            payload = consultar_auxiliar_portal(
                request.query_params.get("fechaInicial"),
                request.query_params.get("fechaFinal"),
            )
            resp = Response(payload, status=status.HTTP_200_OK)
            registrar_auditoria_conciliacion(
                request=request,
                endpoint=endpoint,
                empresa_id=empresa_id,
                usuario_id=getattr(user, "id", None),
                status_code=resp.status_code,
                inicio=inicio,
                extra={
                    "cuentas_saldo_inicial": len(payload.get("saldo_inicial") or []),
                    "cuentas_saldo_final": len(payload.get("saldo_final") or []),
                },
            )
            return resp
        except ConciliacionError as exc:
            resp = Response(exc.detail, status=exc.status_code)
        except Exception:
            logger.exception(
                "Error inesperado en auxiliar conciliación empresa_id=%s", empresa_id
            )
            resp = Response(
                {"detail": "Error interno al consultar el auxiliar contable."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        registrar_auditoria_conciliacion(
            request=request,
            endpoint=endpoint,
            empresa_id=empresa_id,
            usuario_id=getattr(user, "id", None),
            status_code=resp.status_code,
            inicio=inicio,
        )
        return resp
