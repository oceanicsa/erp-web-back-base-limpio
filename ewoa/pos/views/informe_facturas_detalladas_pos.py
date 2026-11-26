"""
GET informe de facturas detalladas POS (JSON o PDF con ``imprimir=true`` en query).

URL: ``/api/pos/informe/facturas-detalladas/``

Parámetros: :class:`ewoa.pos.services.facturas_detalladas_pos_service.FacturasDetalladasPosService`.
"""

from django.http import FileResponse
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.inventory.errors.errores_documento import DocumentoPermissionError
from ewoa.pos.services.facturas_detalladas_pos_service import (
    FacturasDetalladasPosService,
)
from ewoa.utils.permissions import get_dynamic_permissions


class InformeFacturasDetalladasPosView(APIView):
    permission_classes = [
        get_dynamic_permissions(
            ["inventory.view_documento"],
            methods=["GET"],
        )
    ]

    def get(self, request, *_args, **_kwargs):
        try:
            out = FacturasDetalladasPosService.respuesta_desde_peticion(
                request.user, request
            )
            if isinstance(out, FileResponse):
                return out
            return Response(out, status=status.HTTP_200_OK)
        except ValueError as e:
            return Response(
                {"error": str(e), "code": "FACTURAS_DET_VALIDATION"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except DocumentoPermissionError as e:
            return Response(e.detail, status=e.status_code)
