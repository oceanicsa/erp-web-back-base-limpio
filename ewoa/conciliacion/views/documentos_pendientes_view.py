"""
POST /api/conciliacion/documentos-pendientes/

Recibe documentos electrónicos faltantes del Portal de Conciliación DIAN
y los crea en el ERP con estado_contabilizacion = PENDIENTE.

Autenticación: sesión ERP o JWT Bearer (portal).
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
from ewoa.conciliacion.services.documentos_portal_service import (
    recibir_documentos_pendientes,
)
from ewoa.conciliacion.utils.validacion import (
    obtener_empresa_id_usuario,
    registrar_auditoria_conciliacion,
    resolver_empresa_conciliacion,
)
from ewoa.core.utils.plan_modulo import empresa_tiene_modulo_contabilidad

logger = logging.getLogger(__name__)


class ConciliacionDocumentosPendientesView(APIView):
    """
    POST /api/conciliacion/documentos-pendientes/

    Body: array de documentos con tipo_documento, cufe, prefijo, folio,
    fecha, nit, nombre, iva, impuestos, total.
    """

    authentication_classes = [
        ConciliacionJWTAuthentication,
        SessionAuthentication,
    ]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        inicio = time.monotonic()
        user = request.user
        empresa_id = obtener_empresa_id_usuario(user)
        endpoint = request.path

        try:
            empresa_id = resolver_empresa_conciliacion(
                request,
                requerir_empresa_id_param=False,
                verificar_modulo_fn=empresa_tiene_modulo_contabilidad,
            )
            resultados = recibir_documentos_pendientes(user, request.data)
            resp = Response({"resultados": resultados}, status=status.HTTP_200_OK)
            registrar_auditoria_conciliacion(
                request=request,
                endpoint=endpoint,
                empresa_id=empresa_id,
                usuario_id=getattr(user, "id", None),
                status_code=resp.status_code,
                inicio=inicio,
                extra={"total_documentos": len(resultados)},
            )
            return resp
        except ConciliacionError as exc:
            resp = Response(exc.detail, status=exc.status_code)
        except Exception:
            logger.exception(
                "Error inesperado recibiendo documentos portal empresa_id=%s",
                empresa_id,
            )
            resp = Response(
                {"detail": "Error interno al procesar los documentos."},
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
