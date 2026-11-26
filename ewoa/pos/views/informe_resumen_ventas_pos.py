"""
GET resumen de ventas POS (JSON o PDF tirilla con ``imprimir=true`` en query).

URL: ``/api/pos/informe/resumen-ventas/``

Parámetros y validación: :class:`ewoa.pos.services.resumen_ventas_pos_service.ResumenVentasPosService`.
"""

from django.http import FileResponse
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.inventory.errors.errores_documento import DocumentoPermissionError
from ewoa.pos.services.resumen_ventas_pos_service import ResumenVentasPosService
from ewoa.utils.permissions import get_dynamic_permissions


class InformeResumenVentasPosView(APIView):
    permission_classes = [
        get_dynamic_permissions(
            ["inventory.view_documento"],
            methods=["GET"],
        )
    ]

    def get(self, request, *_args, **_kwargs):
        return self._handle(request)

    def _handle(self, request):
        try:
            out = ResumenVentasPosService.respuesta_desde_peticion(
                request.user, request
            )
            if isinstance(out, FileResponse):
                return out
            return Response(out, status=status.HTTP_200_OK)
        except ValueError as e:
            return Response(
                {"error": str(e), "code": "RESUMEN_VENTAS_VALIDATION"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except DocumentoPermissionError as e:
            return Response(e.detail, status=e.status_code)
