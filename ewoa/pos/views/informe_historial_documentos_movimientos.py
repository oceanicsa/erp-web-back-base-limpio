"""
GET historial de documentos para movimientos diseño B (JSON).

URL: ``/api/pos/informe/historial-documentos-movimientos/``

Mismos query params que facturas detalladas POS, con filtros de consulta ampliados
(ver :class:`ewoa.pos.services.historial_documentos_movimientos_service.HistorialDocumentosMovimientosService`).
"""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.inventory.errors.errores_documento import DocumentoPermissionError
from ewoa.pos.services.historial_documentos_movimientos_service import (
    HistorialDocumentosMovimientosService,
)
from ewoa.utils.permissions import get_dynamic_permissions


class InformeHistorialDocumentosMovimientosView(APIView):
    permission_classes = [
        get_dynamic_permissions(
            ["inventory.view_documento"],
            methods=["GET"],
        )
    ]

    def get(self, request, *_args, **_kwargs):
        try:
            out = HistorialDocumentosMovimientosService.respuesta_desde_peticion(
                request.user, request
            )
            return Response(out, status=status.HTTP_200_OK)
        except ValueError as e:
            return Response(
                {"error": str(e), "code": "HISTORIAL_MOV_VALIDATION"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except DocumentoPermissionError as e:
            return Response(e.detail, status=e.status_code)
