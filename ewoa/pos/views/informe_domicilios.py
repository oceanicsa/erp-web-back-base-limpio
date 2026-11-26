"""GET informe de domicilios POS (JSON o PDF tirilla con ``imprimir=true``)."""

import dataclasses
from decimal import Decimal

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.inventory.errors.errores_documento import DocumentoPermissionError
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.pos.errors.errores_informe_domicilios import InformeDomiciliosValidationError
from ewoa.pos.services.informe_domicilios_service import InformeDomiciliosService
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import parse_bool_param


def _hacer_serializable(obj):
    """Convierte dataclass/Decimal anidados a tipos nativos JSON."""
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {k: _hacer_serializable(v) for k, v in dataclasses.asdict(obj).items()}
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, list):
        return [_hacer_serializable(i) for i in obj]
    if isinstance(obj, dict):
        return {k: _hacer_serializable(v) for k, v in obj.items()}
    return obj


class InformeDomiciliosView(APIView):
    permission_classes = [
        get_dynamic_permissions(
            ["inventory.view_documento"],
            methods=["GET"],
        )
    ]

    def get(self, request, *_args, **_kwargs):
        try:
            params = InformeDomiciliosService.params_desde_query(request.query_params)
            if parse_bool_param(request.query_params, "imprimir", default=False):
                return InformeDomiciliosService.generar_pdf(request.user, params)
            DocumentoService.validate_permissions(request.user, "read")
            payload = InformeDomiciliosService._build_payload(request.user, params)
            return Response(
                {
                    "message": "Informe de domicilios generado exitosamente",
                    "data": _hacer_serializable(payload),
                },
                status=status.HTTP_200_OK,
            )
        except InformeDomiciliosValidationError as e:
            return Response(e.detail, status=e.status_code)
        except DocumentoPermissionError as e:
            return Response(e.detail, status=e.status_code)
