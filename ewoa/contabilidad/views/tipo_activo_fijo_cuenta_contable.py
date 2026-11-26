"""API — tipos de activo fijo / cuentas contables (HU-AF-05)."""

from django.http import Http404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from ewoa.contabilidad.errors.errores_contabilidad import (
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)
from ewoa.contabilidad.errors.errores_tipo_activo_fijo_cuenta_contable import (
    TipoActivoFijoCuentaContableDatoRequeridoError,
    TipoActivoFijoCuentaContableDatosInvalidosError,
    TipoActivoFijoCuentaContableEnUsoError,
    TipoActivoFijoCuentaContableExistenteError,
    TipoActivoFijoCuentaContableNoEncontradaError,
    TipoActivoFijoCuentaContablePermissionError,
    TipoActivoFijoInactivoError,
    TipoActivoFijoNoEncontradoError,
)
from ewoa.contabilidad.models.tipo_activo_fijo_cuenta_contable import (
    TipoActivoFijoCuentaContable,
)
from ewoa.contabilidad.serializers.tipo_activo_fijo_cuenta_contable import (
    TipoActivoFijoCuentaContableSerializer,
)
from ewoa.contabilidad.services.tipo_activo_fijo_cuenta_contable_service import (
    TipoActivoFijoCuentaContableService,
)
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.utils.permissions import get_dynamic_permissions


class TipoActivoFijoCuentaContableViewSet(CustomModelViewSet, viewsets.ModelViewSet):
    serializer_class = TipoActivoFijoCuentaContableSerializer
    service_class = TipoActivoFijoCuentaContableService
    permission_error_class = TipoActivoFijoCuentaContablePermissionError
    queryset = TipoActivoFijoCuentaContable.objects.all()
    http_method_names = ["get", "post", "put", "delete", "head", "options"]

    def get_queryset(self):
        queryset = TipoActivoFijoCuentaContableService.queryset_listado()
        request = getattr(self, "request", None)
        if request is not None:
            tipo = request.query_params.get("tipo_activo_fijo")
            if tipo not in (None, ""):
                try:
                    queryset = queryset.filter(tipo_activo_fijo_id=int(tipo))
                except (TypeError, ValueError):
                    pass
            if request.query_params.get("ordering"):
                return queryset
        return queryset.order_by(
            "tipo_activo_fijo__codigo",
        )

    def list(self, request, *args, **kwargs):
        try:
            TipoActivoFijoCuentaContableService.validar_permiso_ver(user=request.user)
        except TipoActivoFijoCuentaContablePermissionError as error:
            return Response(error.detail, status=error.status_code)

        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(queryset, many=True)
        return Response(
            {
                "message": "Listado de cuentas contables por tipo de activo fijo",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def retrieve(self, request, *args, **kwargs):
        try:
            registro = TipoActivoFijoCuentaContableService.obtener(
                user=request.user,
                registro_id=int(kwargs["pk"]),
            )
        except TipoActivoFijoCuentaContablePermissionError as error:
            return Response(error.detail, status=error.status_code)
        except TipoActivoFijoCuentaContableNoEncontradaError as error:
            return Response(error.detail, status=error.status_code)

        serializer = self.get_serializer(registro)
        return Response(
            {
                "message": "Detalle de la configuración contable del tipo de activo fijo",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def create(self, request, *args, **kwargs):
        try:
            registro = TipoActivoFijoCuentaContableService.adicionar(
                user=request.user,
                payload=request.data,
            )
        except (
            TipoActivoFijoCuentaContablePermissionError,
            TipoActivoFijoCuentaContableDatoRequeridoError,
            TipoActivoFijoCuentaContableExistenteError,
            TipoActivoFijoCuentaContableDatosInvalidosError,
            TipoActivoFijoNoEncontradoError,
            TipoActivoFijoInactivoError,
            PlanDeCuentasNoEncontradaError,
            PlanDeCuentasInactivaError,
            PlanDeCuentasTipoMovimientoRequeridaError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        serializer = self.get_serializer(registro)
        return Response(
            {
                "message": (
                    "La cuenta contable se asoció correctamente al tipo de activo fijo"
                ),
                "data": serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        try:
            registro = TipoActivoFijoCuentaContableService.modificar(
                user=request.user,
                registro_id=int(kwargs["pk"]),
                payload=request.data,
            )
        except TipoActivoFijoCuentaContableNoEncontradaError as error:
            return Response(error.detail, status=error.status_code)
        except (
            TipoActivoFijoCuentaContablePermissionError,
            TipoActivoFijoCuentaContableDatoRequeridoError,
            TipoActivoFijoCuentaContableExistenteError,
            TipoActivoFijoCuentaContableDatosInvalidosError,
            PlanDeCuentasNoEncontradaError,
            PlanDeCuentasInactivaError,
            PlanDeCuentasTipoMovimientoRequeridaError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        serializer = self.get_serializer(registro)
        return Response(
            {
                "message": "La cuenta contable se actualizó correctamente",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def destroy(self, request, *args, **kwargs):
        try:
            registro = self.get_object()
        except (NotFound, Http404):
            error = TipoActivoFijoCuentaContableNoEncontradaError()
            return Response(error.detail, status=error.status_code)

        datos_respuesta = self.get_serializer(registro).data
        try:
            TipoActivoFijoCuentaContableService.eliminar(
                user=request.user,
                registro=registro,
            )
        except (
            TipoActivoFijoCuentaContablePermissionError,
            TipoActivoFijoCuentaContableEnUsoError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": (
                    "La configuración de tipo de activo fijo se eliminó correctamente"
                ),
                "data": datos_respuesta,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["delete"],
        url_path="delete-all",
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.delete_tipoactivofijocuentacontable"],
                methods=["DELETE"],
            )
        ],
    )
    def delete_all(self, request):
        try:
            resultado = TipoActivoFijoCuentaContableService.eliminar_todos(
                user=request.user
            )
        except TipoActivoFijoCuentaContablePermissionError as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {
                "message": "Proceso de eliminación masiva finalizado",
                "data": resultado,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.tipoactivofijocuentacontable_export"],
                methods=["GET"],
            )
        ],
    )
    def exportar(self, request):
        try:
            TipoActivoFijoCuentaContableService.validar_permiso_ver(user=request.user)
        except TipoActivoFijoCuentaContablePermissionError as error:
            return Response(error.detail, status=error.status_code)
        return exportar_desde_request(
            request,
            TipoActivoFijoCuentaContable,
            order_by="tipo_activo_fijo__codigo",
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.tipoactivofijocuentacontable_print"],
                methods=["GET"],
            )
        ],
    )
    def imprimir(self, request):
        try:
            TipoActivoFijoCuentaContableService.validar_permiso_ver(user=request.user)
        except TipoActivoFijoCuentaContablePermissionError as error:
            return Response(error.detail, status=error.status_code)
        return exportar_desde_request(
            request,
            TipoActivoFijoCuentaContable,
            order_by="tipo_activo_fijo__codigo",
        )
