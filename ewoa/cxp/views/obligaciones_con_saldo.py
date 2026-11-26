"""Endpoint obligaciones con saldo CxP."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.services.obligaciones_con_saldo_service import ObligacionesConSaldoService
from ewoa.utils.permissions import get_dynamic_permissions


class ObligacionesConSaldoView(APIView):
    permission_classes = [
        get_dynamic_permissions(["cxp.view_documentocxp"], methods=["GET"])
    ]

    def get(self, request):
        try:
            result = ObligacionesConSaldoService.consultar(
                request.user,
                fecha=request.query_params.get("fecha"),
                tercero=request.query_params.get("tercero"),
            )
            return Response(result, status=status.HTTP_200_OK)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)
