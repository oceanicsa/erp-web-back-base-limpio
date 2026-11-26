"""GET informe Estado de Resultados (JSON, PDF o Excel)."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.contabilidad.errors.errores_informe_estado_resultados import (
    EstadoResultadosDatoRequeridoError,
    EstadoResultadosDatosInvalidosError,
    EstadoResultadosPermissionError,
)
from ewoa.contabilidad.services.estado_resultados_service import EstadoResultadosService


class EstadoResultadosInformeView(APIView):
    """Informe estado de resultados — permiso validado en el servicio."""

    def get(self, request, *_args, **_kwargs):
        try:
            formato = (request.query_params.get("formato") or "json").strip().lower()
            if formato == "pdf":
                return EstadoResultadosService.generar_pdf(
                    request.user, request.query_params, request=request
                )
            if formato in ("excel", "xlsx"):
                return EstadoResultadosService.generar_excel(
                    request.user, request.query_params, request=request
                )
            payload = EstadoResultadosService.generar_json(
                request.user, request.query_params
            )
            return Response(payload, status=status.HTTP_200_OK)
        except EstadoResultadosPermissionError as exc:
            return Response(exc.detail, status=exc.status_code)
        except (
            EstadoResultadosDatoRequeridoError,
            EstadoResultadosDatosInvalidosError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)
