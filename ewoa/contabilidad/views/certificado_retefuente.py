"""Endpoint — certificado de retención en la fuente."""

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.common.errors.errores_periodo import PeriodoNotFoundError
from ewoa.common.errors.errores_tercero import TerceroNotFoundError
from ewoa.contabilidad.errors.errores_contabilidad import (
    ContabilidadError,
    PlanDeCuentasNoEncontradaError,
)
from ewoa.contabilidad.errors.errores_informe_certificado_retefuente import (
    CertificadoRetefuentePermissionError,
)
from ewoa.contabilidad.services.certificado_retefuente_service import (
    CertificadoRetefuenteService,
)
from ewoa.utils.request_parsers import parse_bool_param


class CertificadoRetefuenteView(APIView):
    """
    GET ``/api/contabilidad/informe/certificado-retefuente/``

    - Por defecto: JSON con certificados generados.
    - ``imprimir=true``: PDF (todos los certificados en un archivo).
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            if parse_bool_param(request.query_params, "imprimir", default=False):
                return CertificadoRetefuenteService.generar_pdf(
                    request.user,
                    request.query_params,
                    request=request,
                )
            datos = CertificadoRetefuenteService.generar_json(
                request.user,
                request.query_params,
                request=request,
            )
            return Response(datos)
        except (
            CertificadoRetefuentePermissionError,
            ContabilidadError,
            PeriodoNotFoundError,
            PlanDeCuentasNoEncontradaError,
            TerceroNotFoundError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)
