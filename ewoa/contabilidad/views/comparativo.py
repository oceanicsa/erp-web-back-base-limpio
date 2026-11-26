"""Vistas GET informes comparativos contables."""

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.common.errors.errores_centro_costo import CentroCostoNotFoundError
from ewoa.common.errors.errores_periodo import PeriodoNotFoundError
from ewoa.common.errors.errores_tercero import TerceroNotFoundError
from ewoa.contabilidad.errors.errores_contabilidad import PlanDeCuentasNoEncontradaError
from ewoa.contabilidad.errors.errores_informe_comparativo import (
    ComparativoDatoRequeridoError,
    ComparativoDatosInvalidosError,
    ComparativoPermissionError,
)
from ewoa.contabilidad.services.comparativo_cuenta_periodo_service import (
    ComparativoCuentaPeriodoService,
)
from ewoa.contabilidad.services.comparativo_cuentas_rango_periodos_service import (
    ComparativoCuentasRangoPeriodosService,
)
from ewoa.contabilidad.services.comparativo_grupos_cuentas_service import (
    ComparativoGruposCuentasService,
)
from ewoa.contabilidad.services.comparativo_tercero_service import (
    ComparativoTerceroService,
)


def _dispatch(service, request):
    formato = (request.query_params.get("formato") or "json").strip().lower()
    if formato == "pdf":
        return service.generar_pdf(request.user, request.query_params, request=request)
    if formato in ("excel", "xlsx"):
        return service.generar_excel(
            request.user, request.query_params, request=request
        )
    payload = service.generar_json(request.user, request.query_params)
    return Response(payload, status=status.HTTP_200_OK)


class _ComparativoBaseView(APIView):
    service = None
    permission_error_class = ComparativoPermissionError
    permission_classes = [IsAuthenticated]

    def get(self, request, *_args, **_kwargs):
        try:
            return _dispatch(self.service, request)
        except ComparativoPermissionError as exc:
            return Response(exc.detail, status=exc.status_code)
        except (
            ComparativoDatoRequeridoError,
            ComparativoDatosInvalidosError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)
        except PlanDeCuentasNoEncontradaError as exc:
            return Response(exc.detail, status=exc.status_code)
        except TerceroNotFoundError as exc:
            return Response(exc.detail, status=exc.status_code)
        except CentroCostoNotFoundError as exc:
            return Response(exc.detail, status=exc.status_code)
        except PeriodoNotFoundError as exc:
            return Response(exc.detail, status=exc.status_code)


class ComparativoTerceroInformeView(_ComparativoBaseView):
    service = ComparativoTerceroService


class ComparativoCuentaPeriodoInformeView(_ComparativoBaseView):
    service = ComparativoCuentaPeriodoService


class ComparativoGruposCuentasInformeView(_ComparativoBaseView):
    service = ComparativoGruposCuentasService


class ComparativoCuentasRangoPeriodosInformeView(_ComparativoBaseView):
    service = ComparativoCuentasRangoPeriodosService
