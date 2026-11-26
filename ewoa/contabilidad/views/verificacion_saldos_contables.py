"""API — verificación de saldos contables."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.common.errors.errores_periodo import PeriodoClosedError, PeriodoNotFoundError
from ewoa.contabilidad.errors.errores_contabilidad import (
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)
from ewoa.contabilidad.errors.errores_verificacion_saldos_contables import (
    SaldoContableDatoRequeridoError,
    SaldoContablePermissionError,
    SaldoContableVerificacionErrorInesperadoError,
)
from ewoa.contabilidad.services.verificacion_saldos_contables_service import (
    VerificacionSaldosContablesService,
)
from ewoa.utils.permissions import get_dynamic_permissions


class VerificacionSaldosContablesView(APIView):
    permission_classes = [
        get_dynamic_permissions(
            ["contabilidad.add_tmpsaldocontabilidadverificacion"],
            methods=["POST"],
        )
    ]

    def post(self, request):
        try:
            resultado = VerificacionSaldosContablesService.verificar(
                user=request.user,
                data=request.data,
            )
        except (
            SaldoContablePermissionError,
            SaldoContableDatoRequeridoError,
            PlanDeCuentasNoEncontradaError,
            PlanDeCuentasInactivaError,
            PlanDeCuentasTipoMovimientoRequeridaError,
            PeriodoNotFoundError,
            PeriodoClosedError,
            SaldoContableVerificacionErrorInesperadoError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        return Response(resultado, status=status.HTTP_200_OK)
