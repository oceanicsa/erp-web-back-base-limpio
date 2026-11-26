"""Endpoint para verificar/corregir saldos CxP."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.services.verificacion_saldos_cxp_service import (
    VerificacionSaldosCxpService,
)
from ewoa.utils.permissions import get_dynamic_permissions


class VerificacionSaldosCxpView(APIView):
    permission_classes = [
        get_dynamic_permissions(["cxp.change_documentocxp"], methods=["POST"])
    ]

    def post(self, request):
        try:
            result = VerificacionSaldosCxpService.ejecutar(
                data=request.data,
                user=request.user,
            )
            return Response(result, status=status.HTTP_200_OK)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)
