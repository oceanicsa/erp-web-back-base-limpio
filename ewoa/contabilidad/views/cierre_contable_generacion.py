"""API — generación de cierres contables."""

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from ewoa.common.errors.errores_periodo import PeriodoCreateError
from ewoa.contabilidad.errors.errores_cierre_contable import (
    CierreContableCuentaCierreConflictoError,
    CierreContableDatoRequeridoError,
    CierreContableDatosInvalidosError,
    CierreContableEnUsoError,
    CierreContableExistenteError,
    CierreContableGeneracionEnCursoError,
    CierreContableGeneracionNoEncontradaError,
    CierreContableGeneracionYaCompletadaError,
    CierreContableNoEncontradoError,
    CierreContablePermissionError,
    CierreContableTipoComprobanteNoDefinidoError,
    CierreContableTipoComprobanteNoPermitidoError,
)
from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_tipo_comprobante import (
    TipoComprobanteInactivoError,
    TipoComprobanteNoEncontradoError,
)
from ewoa.contabilidad.models.cierre_contable import CierreContable
from ewoa.contabilidad.services.cierre_contable_generacion_service import (
    CierreContableGeneracionService,
)
from ewoa.core.utils.viewsets import CustomModelViewSet


class CierreContableGeneracionViewSet(CustomModelViewSet, viewsets.GenericViewSet):
    queryset = CierreContable.objects.all()
    permission_error_class = CierreContablePermissionError
    http_method_names = ["post", "get", "head", "options"]

    def _manejar_errores(self, error):
        if hasattr(error, "detail") and hasattr(error, "status_code"):
            return Response(error.detail, status=error.status_code)
        if isinstance(error, ContabilidadError):
            return Response(error.detail, status=error.status_code)
        raise error

    @action(detail=True, methods=["post"], url_path="generacion")
    def generacion(self, request, pk=None):
        try:
            resultado = CierreContableGeneracionService.lanzar_generacion(
                user=request.user,
                cierre_id=int(pk),
                payload=request.data,
            )
        except (
            CierreContablePermissionError,
            CierreContableNoEncontradoError,
            CierreContableDatoRequeridoError,
            CierreContableDatosInvalidosError,
            CierreContableGeneracionEnCursoError,
            CierreContableGeneracionYaCompletadaError,
            CierreContableTipoComprobanteNoDefinidoError,
            CierreContableTipoComprobanteNoPermitidoError,
            TipoComprobanteNoEncontradoError,
            TipoComprobanteInactivoError,
            PeriodoCreateError,
        ) as error:
            return self._manejar_errores(error)

        return Response(resultado, status=status.HTTP_202_ACCEPTED)

    @action(
        detail=True,
        methods=["get"],
        url_path=r"generacion/(?P<tarea_id>\d+)",
    )
    def consultar_generacion(self, request, pk=None, tarea_id=None):
        try:
            resultado = CierreContableGeneracionService.consultar_estado(
                user=request.user,
                tarea_id=int(tarea_id),
                cierre_id=int(pk),
            )
        except (
            CierreContablePermissionError,
            CierreContableGeneracionNoEncontradaError,
        ) as error:
            return self._manejar_errores(error)

        return Response(resultado, status=status.HTTP_200_OK)
