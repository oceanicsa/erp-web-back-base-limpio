"""
Vista: Documentos Electrónicos para el Portal de Conciliación (HU-CDE-001).

GET /api/conciliacion/documentos-electronicos/
GET /api/documentos-electronicos/  (alias spec)

Parámetros query:
    empresaId     (Integer, requerido)
    fechaInicial  (YYYY-MM-DD, requerido)
    fechaFinal    (YYYY-MM-DD, requerido)
    tiposDocumento (ignorado – se retornan todos los electrónicos)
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
from ewoa.conciliacion.errors.errores_conciliacion import (
    ConciliacionError,
    ConciliacionSinModuloContabilidadError,
)
from ewoa.conciliacion.services.documentos_electronicos_service import (
    consultar_documentos_electronicos,
)
from ewoa.conciliacion.utils.validacion import (
    obtener_empresa_id_usuario,
    registrar_auditoria_conciliacion,
    resolver_empresa_conciliacion,
)
from ewoa.core.utils.plan_modulo import empresa_tiene_modulo_contabilidad

logger = logging.getLogger(__name__)


class ConciliacionDocumentosElectronicosView(APIView):
    """Retorna documentos electrónicos del período para conciliación DIAN."""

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
            documentos = consultar_documentos_electronicos(
                request.query_params.get("fechaInicial"),
                request.query_params.get("fechaFinal"),
            )
            resp = Response(documentos)
            registrar_auditoria_conciliacion(
                request=request,
                endpoint=endpoint,
                empresa_id=empresa_id,
                usuario_id=getattr(user, "id", None),
                status_code=resp.status_code,
                inicio=inicio,
                extra={"total_documentos": len(documentos)},
            )
            return resp
        except ConciliacionError as exc:
            resp = Response(exc.detail, status=exc.status_code)
        except Exception:
            logger.exception(
                "Error inesperado en documentos-electrónicos conciliación empresa_id=%s",
                empresa_id,
            )
            resp = Response(
                {"detail": "Error interno al consultar los documentos electrónicos."},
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
