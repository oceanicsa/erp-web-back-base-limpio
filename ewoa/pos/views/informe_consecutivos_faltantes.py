"""GET informe de consecutivos faltantes (JSON o PDF tirilla con ``imprimir=true``)."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.inventory.errors.errores_documento import DocumentoPermissionError
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.pos.errors.errores_informe_consecutivos_faltantes import (
    InformeConsecutivosFaltantesValidationError,
)
from ewoa.pos.services.informe_consecutivos_faltantes_service import (
    InformeConsecutivosFaltantesService,
)
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import parse_bool_param


class InformeConsecutivosFaltantesView(APIView):
    permission_classes = [
        get_dynamic_permissions(
            ["inventory.view_documento"],
            methods=["GET"],
        )
    ]

    def get(self, request, *_args, **_kwargs):
        try:
            params = InformeConsecutivosFaltantesService.params_desde_query(
                request.query_params
            )
            if parse_bool_param(request.query_params, "imprimir", default=False):
                return InformeConsecutivosFaltantesService.generar_pdf(
                    request.user, params
                )
            DocumentoService.validate_permissions(request.user, "read")
            payload = InformeConsecutivosFaltantesService._build_payload(
                request.user, params
            )
            return Response(
                {
                    "message": "Informe de consecutivos faltantes generado exitosamente",
                    "data": payload,
                },
                status=status.HTTP_200_OK,
            )
        except InformeConsecutivosFaltantesValidationError as exc:
            return Response(exc.detail, status=exc.status_code)
        except DocumentoPermissionError as exc:
            return Response(exc.detail, status=exc.status_code)
