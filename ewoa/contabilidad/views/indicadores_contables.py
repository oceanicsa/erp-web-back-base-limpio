"""
API REST — dashboard Indicadores contables (HU-IND-001).

Base: ``/api/contabilidad/indicadores/``

Lazy loading: el front carga ``resumen/`` y luego cada bloque para gráficos.
"""

from __future__ import annotations

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.contabilidad.errors.errores_indicadores_contables import (
    IndicadoresDatoRequeridoError,
    IndicadoresDatosInvalidosError,
    IndicadoresPeriodoError,
    IndicadoresPermissionError,
)
from ewoa.contabilidad.services.indicadores_contables_service import (
    IndicadoresContablesService,
)

_ERRORES = (
    IndicadoresPermissionError,
    IndicadoresDatoRequeridoError,
    IndicadoresDatosInvalidosError,
    IndicadoresPeriodoError,
)


def _parse_periodo_query(request) -> tuple[int | None, int | None]:
    anio_raw = request.query_params.get("anio")
    mes_raw = request.query_params.get("mes")
    anio = int(anio_raw) if anio_raw not in (None, "") else None
    mes = int(mes_raw) if mes_raw not in (None, "") else None
    return anio, mes


class _IndicadoresBaseView(APIView):
    permission_classes = [IsAuthenticated]
    bloque = "resumen"

    def get(self, request):
        try:
            anio, mes = _parse_periodo_query(request)
            data = getattr(IndicadoresContablesService, self.bloque)(
                request.user, anio=anio, mes=mes
            )
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        except (TypeError, ValueError):
            error = IndicadoresDatosInvalidosError(
                "Los parámetros del período no son válidos.",
                field="periodo",
            )
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": f"Indicadores — {self.bloque.replace('_', ' ')}", "data": data},
            status=status.HTTP_200_OK,
        )


class IndicadoresResumenView(_IndicadoresBaseView):
    """GET ``/api/contabilidad/indicadores/resumen/``"""

    bloque = "resumen"


class IndicadoresEstadoResultadosView(_IndicadoresBaseView):
    """GET ``/api/contabilidad/indicadores/estado-resultados/``"""

    bloque = "estado_resultados"


class IndicadoresBalanceGeneralView(_IndicadoresBaseView):
    """GET ``/api/contabilidad/indicadores/balance-general/``"""

    bloque = "balance_general"


class IndicadoresFlujoCajaView(_IndicadoresBaseView):
    """GET ``/api/contabilidad/indicadores/flujo-caja/``"""

    bloque = "flujo_caja"


class IndicadoresProyeccionImpuestosView(_IndicadoresBaseView):
    """GET ``/api/contabilidad/indicadores/proyeccion-impuestos/``"""

    bloque = "proyeccion_impuestos"


class IndicadoresProyeccionImpuestosCuentasView(APIView):
    """GET/PUT ``/api/contabilidad/indicadores/proyeccion-impuestos/cuentas/``"""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            from ewoa.contabilidad.services.indicadores_proyeccion_config_service import (
                IndicadoresProyeccionConfigService,
            )

            payload = IndicadoresProyeccionConfigService.obtener_config(request.user)
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(payload, status=status.HTTP_200_OK)

    def put(self, request):
        try:
            from ewoa.contabilidad.services.indicadores_proyeccion_config_service import (
                IndicadoresProyeccionConfigService,
            )

            payload = IndicadoresProyeccionConfigService.guardar_config(
                request.user, request.data
            )
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(payload, status=status.HTTP_200_OK)


class IndicadoresCarteraView(_IndicadoresBaseView):
    """GET ``/api/contabilidad/indicadores/cartera/``"""

    bloque = "cartera"


class IndicadoresCuentasPorPagarView(_IndicadoresBaseView):
    """GET ``/api/contabilidad/indicadores/cuentas-por-pagar/``"""

    bloque = "cuentas_por_pagar"


class IndicadoresSaldosBancariosView(_IndicadoresBaseView):
    """GET ``/api/contabilidad/indicadores/saldos-bancarios/``"""

    bloque = "saldos_bancarios"


class IndicadoresDocumentosDescuadradosView(_IndicadoresBaseView):
    """GET ``/api/contabilidad/indicadores/documentos-descuadrados/``"""

    bloque = "documentos_descuadrados"
