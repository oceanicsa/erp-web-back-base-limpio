"""
GET/POST informe de ventas POS (JSON o PDF tirilla con ``imprimir=true``).

URLs:

- ``/api/pos/informe-ventas/`` (histórico)
- ``/api/pos/informe/ventas-agrupadas/`` (especificación fecha_inicial / bodega / agrupacion)
"""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.inventory.errors.errores_documento import DocumentoPermissionError
from ewoa.pos.services.informe_ventas_pos_service import (
    InformeVentasPosService,
    build_params_from_dict,
)
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import parse_bool_param


def _merge_request_data(request) -> dict:
    data = {}
    if hasattr(request, "data"):
        raw_data = request.data
        if isinstance(raw_data, dict):
            data.update(raw_data)
        elif hasattr(raw_data, "items"):
            data.update(dict(raw_data.items()))
    q = request.query_params
    for key in (
        "fecha_inicial",
        "fecha_final",
        "fecha_desde",
        "fecha_hasta",
        "bodega",
        "bodega_id",
        "agrupacion",
        "informe_por",
        "agrupar_por",
        "sin_iva",
        "precios_sin_iva",
        "grupo_id_desde",
        "grupo_id_hasta",
        "imprimir",
    ):
        if key in q and q.get(key) not in (None, ""):
            if key not in data or data.get(key) in (None, ""):
                data[key] = q.get(key)
    return data


class InformeVentasPosView(APIView):
    permission_classes = [
        get_dynamic_permissions(
            ["inventory.view_documento"],
            methods=["GET", "POST"],
        )
    ]

    def get(self, request, *args, **kwargs):
        return self._handle(request)

    def post(self, request, *args, **kwargs):
        return self._handle(request)

    def _handle(self, request):
        try:
            merged = _merge_request_data(request)
            params = build_params_from_dict(merged, request.query_params)
            imprimir = parse_bool_param(
                getattr(request, "query_params", {}),
                "imprimir",
                default=False,
            )
            if "imprimir" in merged:
                raw_imp = merged.get("imprimir")
                if isinstance(raw_imp, bool):
                    imprimir = raw_imp
                elif raw_imp is not None:
                    coerced = parse_bool_param(str(raw_imp).strip(), default=None)
                    if coerced is not None:
                        imprimir = coerced

            if imprimir:
                pdf = InformeVentasPosService.generar_pdf_tirilla(request.user, params)
                return pdf

            out = InformeVentasPosService.generar(request.user, params)
            return Response(out, status=status.HTTP_200_OK)
        except ValueError as e:
            return Response(
                {"error": str(e), "code": "INFOVENTAS_VALIDATION"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except DocumentoPermissionError as e:
            return Response(e.detail, status=e.status_code)
        except TypeError as e:
            return Response(
                {"error": str(e), "code": "INFOVENTAS_PARSE"},
                status=status.HTTP_400_BAD_REQUEST,
            )
