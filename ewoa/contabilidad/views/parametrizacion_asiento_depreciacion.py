"""API — parametrización asiento depreciación."""

from rest_framework import status, viewsets
from rest_framework.response import Response

from ewoa.contabilidad.errors.errores_contabilidad import (
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)
from ewoa.contabilidad.errors.errores_parametrizacion_asiento_depreciacion import (
    ParamAsientoDepAsientoDescuadradoError,
    ParamAsientoDepDatoRequeridoError,
    ParamAsientoDepDatosInvalidosError,
    ParamAsientoDepExistenteError,
    ParamAsientoDepNoEncontradaError,
    ParamAsientoDepPermissionError,
)
from ewoa.contabilidad.models.parametrizacion_asiento_depreciacion import (
    ParametrizacionAsientoDepreciacion,
)
from ewoa.contabilidad.serializers.parametrizacion_asiento_depreciacion import (
    ParametrizacionAsientoDepreciacionSerializer,
)
from ewoa.contabilidad.services.parametrizacion_asiento_depreciacion_service import (
    ParametrizacionAsientoDepreciacionService,
)
from ewoa.core.utils.viewsets import CustomModelViewSet

_ERRORES_ESCRITURA = (
    ParamAsientoDepPermissionError,
    ParamAsientoDepDatoRequeridoError,
    ParamAsientoDepDatosInvalidosError,
    ParamAsientoDepExistenteError,
    ParamAsientoDepAsientoDescuadradoError,
    ParamAsientoDepNoEncontradaError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasInactivaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)


class ParametrizacionAsientoDepreciacionViewSet(
    CustomModelViewSet, viewsets.ModelViewSet
):
    serializer_class = ParametrizacionAsientoDepreciacionSerializer
    service_class = ParametrizacionAsientoDepreciacionService
    permission_error_class = ParamAsientoDepPermissionError
    queryset = ParametrizacionAsientoDepreciacion.objects.all()
    http_method_names = ["get", "post", "put", "delete", "head", "options"]

    def get_queryset(self):
        qs = ParametrizacionAsientoDepreciacionService.queryset_listado()
        request = getattr(self, "request", None)
        if request is not None:
            tipo = request.query_params.get("tipo_activo_fijo")
            if tipo not in (None, ""):
                try:
                    qs = qs.filter(tipo_activo_fijo_id=int(tipo))
                except (TypeError, ValueError):
                    pass
            activo = request.query_params.get("activo")
            if activo is not None and str(activo).lower() in (
                "true",
                "1",
                "false",
                "0",
            ):
                qs = qs.filter(activo=str(activo).lower() in ("true", "1"))
        return qs.order_by("nombre", "id")

    def list(self, request, *args, **kwargs):
        try:
            resultado = ParametrizacionAsientoDepreciacionService.listar(request.user)
        except ParamAsientoDepPermissionError as error:
            return Response(error.detail, status=error.status_code)
        return Response(resultado, status=status.HTTP_200_OK)

    def retrieve(self, request, *args, **kwargs):
        try:
            resultado = ParametrizacionAsientoDepreciacionService.obtener(
                request.user, int(kwargs["pk"])
            )
        except (
            ParamAsientoDepPermissionError,
            ParamAsientoDepNoEncontradaError,
        ) as error:
            return Response(error.detail, status=error.status_code)
        return Response(resultado, status=status.HTTP_200_OK)

    def create(self, request, *args, **kwargs):
        try:
            registro = ParametrizacionAsientoDepreciacionService.adicionar(
                request.user, request.data
            )
        except _ERRORES_ESCRITURA as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {
                "message": "Parametrización de asiento de depreciación creada",
                "data": ParametrizacionAsientoDepreciacionSerializer(registro).data,
            },
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        try:
            registro = ParametrizacionAsientoDepreciacionService.modificar(
                request.user, int(kwargs["pk"]), request.data
            )
        except _ERRORES_ESCRITURA as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {
                "message": "Parametrización de asiento de depreciación actualizada",
                "data": ParametrizacionAsientoDepreciacionSerializer(registro).data,
            },
            status=status.HTTP_200_OK,
        )

    def destroy(self, request, *args, **kwargs):
        try:
            ParametrizacionAsientoDepreciacionService.eliminar(
                request.user, int(kwargs["pk"])
            )
        except (
            ParamAsientoDepPermissionError,
            ParamAsientoDepNoEncontradaError,
        ) as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": "Parametrización de asiento de depreciación eliminada"},
            status=status.HTTP_200_OK,
        )
