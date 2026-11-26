"""Endpoint de consulta de movimientos contables (JSON, Excel y PDF)."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.common.errors.errores_centro_costo import CentroCostoNotFoundError
from ewoa.common.errors.errores_periodo import PeriodoNotFoundError
from ewoa.common.errors.errores_tercero import TerceroNotFoundError
from ewoa.contabilidad.errors.errores_contabilidad import (
    ContabilidadError,
    PlanDeCuentasNoEncontradaError,
)
from ewoa.contabilidad.errors.errores_informe_movimiento_consulta import (
    MovimientoConsultaDatoRequeridoError,
    MovimientoConsultaDatosInvalidosError,
    MovimientoConsultaPermissionError,
)
from ewoa.contabilidad.errors.errores_tipo_comprobante import (
    TipoComprobanteNoEncontradoError,
)
from ewoa.contabilidad.services.movimiento_consulta_excel_service import (
    MovimientoConsultaExcelService,
)
from ewoa.contabilidad.services.movimiento_consulta_pdf_service import (
    MovimientoConsultaPdfService,
)
from ewoa.contabilidad.services.movimiento_consulta_service import (
    MovimientoConsultaService,
)


class MovimientoConsultaView(APIView):
    def get(self, request):
        try:
            formato = MovimientoConsultaService.parse_formato(request.query_params)
            if formato == "excel":
                return MovimientoConsultaExcelService.export_excel(request)
            if formato == "pdf":
                return MovimientoConsultaPdfService.export_pdf(request)
            result = MovimientoConsultaService.consultar(
                request.user,
                request.query_params,
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            MovimientoConsultaPermissionError,
            MovimientoConsultaDatoRequeridoError,
            MovimientoConsultaDatosInvalidosError,
            PeriodoNotFoundError,
            PlanDeCuentasNoEncontradaError,
            TerceroNotFoundError,
            CentroCostoNotFoundError,
            TipoComprobanteNoEncontradoError,
            ContabilidadError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)
