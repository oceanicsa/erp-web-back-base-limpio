"""Endpoint para consultar saldo de anticipo por tercero."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.services.catalogos_cxc_service import SaldoAnticipoTerceroService
from ewoa.utils.permissions import get_dynamic_permissions


class SaldoAnticipoTerceroView(APIView):
    permission_classes = [
        get_dynamic_permissions(["cxc.view_recibocaja"], methods=["GET"])
    ]

    def get(self, request):
        try:
            result = SaldoAnticipoTerceroService.consultar(
                request.user,
                fecha=request.query_params.get("fecha"),
                tercero_id=request.query_params.get("tercero"),
            )
            return Response(result, status=status.HTTP_200_OK)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)
