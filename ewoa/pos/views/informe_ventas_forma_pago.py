"""
Informe «ventas por forma de pago» — JSON o PDF tamaño carta con ``imprimir=true``.

URL: ``/api/pos/informe/ventas-forma-pago/``

Parámetros: :class:`ewoa.pos.services.parametros_venta_forma_pago.VentaFormaPagoParametros`.
"""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.inventory.errors.errores_documento import DocumentoPermissionError
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.pos.errors.errores_informe_ventas_forma_pago import (
    InformeVentasFormaPagoValidationError,
)
from ewoa.pos.services.informe_ventas_forma_pago_servicio import (
    construir_servicio_desde_query,
)
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import parse_bool_param


class InformeVentasFormaPagoView(APIView):
    permission_classes = [
        get_dynamic_permissions(
            ["inventory.view_documento"],
            methods=["GET"],
        )
    ]

    def get(self, request, *_args, **_kwargs):
        try:
            servicio = construir_servicio_desde_query(request.query_params)
            if parse_bool_param(request.query_params, "imprimir", default=False):
                return servicio.generar_pdf(request.user)
            DocumentoService.validate_permissions(request.user, "read")
            contexto = servicio._construir_contexto(request.user)
            cabecera = contexto.get("cabecera", {})
            cabecera.pop("logo_base64", None)
            return Response(
                {
                    "message": "Informe de ventas por forma de pago generado exitosamente",
                    "data": contexto,
                },
                status=status.HTTP_200_OK,
            )
        except InformeVentasFormaPagoValidationError as e:
            return Response(e.detail, status=e.status_code)
        except DocumentoPermissionError as e:
            return Response(e.detail, status=e.status_code)
