"""GET informe Balance General (JSON, PDF o Excel)."""

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.contabilidad.errors.errores_informe_balance_general import (
    BalanceGeneralDatoRequeridoError,
    BalanceGeneralDatosInvalidosError,
    BalanceGeneralPermissionError,
)
from ewoa.contabilidad.services.balance_general_service import BalanceGeneralService
from ewoa.utils.permissions import get_dynamic_permissions


class BalanceGeneralInformeView(APIView):
    """Informe balance general."""

    permission_classes = [
        IsAuthenticated,
        get_dynamic_permissions(["contabilidad.view_plandecuentas"], methods=["GET"]),
    ]

    def get(self, request, *_args, **_kwargs):
        try:
            formato = (request.query_params.get("formato") or "json").strip().lower()
            if formato == "pdf":
                return BalanceGeneralService.generar_pdf(
                    request.user, request.query_params, request=request
                )
            if formato in ("excel", "xlsx"):
                return BalanceGeneralService.generar_excel(
                    request.user, request.query_params, request=request
                )
            payload = BalanceGeneralService.generar_json(
                request.user, request.query_params
            )
            return Response(payload, status=status.HTTP_200_OK)
        except BalanceGeneralPermissionError as exc:
            return Response(exc.detail, status=exc.status_code)
        except (
            BalanceGeneralDatoRequeridoError,
            BalanceGeneralDatosInvalidosError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)
