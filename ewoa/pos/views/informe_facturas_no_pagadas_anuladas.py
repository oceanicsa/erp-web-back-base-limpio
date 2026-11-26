"""
Informe facturas no pagadas / anuladas (GET + query).

URL: ``/api/pos/informe/facturas-no-pagadas-anuladas/``

Validación y armado de respuesta en ``InformeFacturasNoPagadasAnuladasService``
(mismo criterio que otros informes POS: vista delgada).
"""

from django.http import FileResponse
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.inventory.errors.errores_documento import DocumentoPermissionError
from ewoa.pos.services.informe_facturas_no_pagadas_anuladas_service import (
    InformeFacturasNoPagadasAnuladasService,
)
from ewoa.utils.permissions import get_dynamic_permissions


class InformeFacturasNoPagadasAnuladasView(APIView):
    permission_classes = [
        get_dynamic_permissions(
            ["inventory.view_documento"],
            methods=["GET"],
        )
    ]

    def get(self, request, *_args, **_kwargs):
        try:
            result = InformeFacturasNoPagadasAnuladasService.respuesta_desde_peticion(
                request.user, request
            )
            if isinstance(result, FileResponse):
                return result
            return Response(result, status=status.HTTP_200_OK)
        except ValueError as e:
            return Response(
                {"error": str(e), "code": "INFFNP_VALIDATION"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except DocumentoPermissionError as e:
            return Response(e.detail, status=e.status_code)
        except TypeError as e:
            return Response(
                {"error": str(e), "code": "INFFNP_PARSE"},
                status=status.HTTP_400_BAD_REQUEST,
            )
