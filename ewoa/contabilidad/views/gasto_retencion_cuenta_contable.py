"""API — gastos / retenciones / cuentas contables."""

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
from ewoa.contabilidad.errors.errores_gasto_retencion_cuenta_contable import (
    GastoRetencionCuentaContableDatoRequeridoError,
    GastoRetencionCuentaContableDatosInvalidosError,
    GastoRetencionCuentaContableEnUsoError,
    GastoRetencionCuentaContableExistenteError,
    GastoRetencionCuentaContableNoEncontradaError,
    GastoRetencionCuentaContablePermissionError,
)
from ewoa.contabilidad.models.gasto_retencion_cuenta_contable import (
    GastoRetencionCuentaContable,
)
from ewoa.contabilidad.serializers.gasto_retencion_cuenta_contable import (
    GastoRetencionCuentaContableSerializer,
    GastoRetencionCuentaContableWriteSerializer,
    serializar_gasto_retencion_api,
)
from ewoa.contabilidad.services.gasto_retencion_cuenta_contable_service import (
    GastoRetencionCuentaContableService,
)
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.inventory.errors.errores_gasto import GastoNotFoundError
from ewoa.utils.permissions import get_dynamic_permissions

_ERRORES_ESCRITURA = (
    GastoRetencionCuentaContablePermissionError,
    GastoRetencionCuentaContableDatoRequeridoError,
    GastoRetencionCuentaContableExistenteError,
    GastoRetencionCuentaContableDatosInvalidosError,
    GastoNotFoundError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasInactivaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)


class GastoRetencionCuentaContableViewSet(CustomModelViewSet, viewsets.ModelViewSet):
    serializer_class = GastoRetencionCuentaContableSerializer
    service_class = GastoRetencionCuentaContableService
    permission_error_class = GastoRetencionCuentaContablePermissionError
    queryset = GastoRetencionCuentaContable.objects.all()
    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options"]

    _SELECT_RELATED = (
        "gasto",
        "gasto__categoria",
        "concepto_retencion",
        "cuenta_retefuente_declarante",
        "cuenta_retefuente_no_declarante",
        "cuenta_reteica_declarante",
        "cuenta_reteica_no_declarante",
    )

    def get_queryset(self):
        queryset = GastoRetencionCuentaContable.objects.select_related(
            *self._SELECT_RELATED
        )
        request = getattr(self, "request", None)
        if request is not None and request.query_params.get("ordering"):
            return queryset
        return queryset.order_by("gasto__nombre", "gasto__codigo")

    def list(self, request, *args, **kwargs):
        try:
            data = GastoRetencionCuentaContableService.listar(user=request.user)
        except GastoRetencionCuentaContablePermissionError as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": "Listado de retenciones contables por gasto",
                "data": data,
            },
            status=status.HTTP_200_OK,
        )

    def retrieve(self, request, *args, **kwargs):
        try:
            data = GastoRetencionCuentaContableService.obtener(
                user=request.user,
                registro_id=int(kwargs["pk"]),
            )
        except GastoRetencionCuentaContablePermissionError as error:
            return Response(error.detail, status=error.status_code)
        except GastoRetencionCuentaContableNoEncontradaError as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": "Detalle de la retención contable del gasto",
                "data": data,
            },
            status=status.HTTP_200_OK,
        )

    def create(self, request, *args, **kwargs):
        serializer = GastoRetencionCuentaContableWriteSerializer(data=request.data)
        if not serializer.is_valid():
            campo = next(iter(serializer.errors.keys()), "gasto")
            error = GastoRetencionCuentaContableDatoRequeridoError(field=str(campo))
            return Response(error.detail, status=error.status_code)
        try:
            data = GastoRetencionCuentaContableService.adicionar(
                user=request.user,
                payload=serializer.validated_data,
            )
        except _ERRORES_ESCRITURA as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": "La retención se asoció correctamente al gasto",
                "data": data,
            },
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        serializer = GastoRetencionCuentaContableWriteSerializer(
            data=request.data, partial=True
        )
        if not serializer.is_valid():
            campo = next(iter(serializer.errors.keys()), "gasto")
            error = GastoRetencionCuentaContableDatoRequeridoError(field=str(campo))
            return Response(error.detail, status=error.status_code)
        try:
            data = GastoRetencionCuentaContableService.modificar(
                user=request.user,
                registro_id=int(kwargs["pk"]),
                payload=serializer.validated_data,
            )
        except GastoRetencionCuentaContableNoEncontradaError as error:
            return Response(error.detail, status=error.status_code)
        except _ERRORES_ESCRITURA as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": "La retención del gasto se actualizó correctamente",
                "data": data,
            },
            status=status.HTTP_200_OK,
        )

    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        if not request.user.has_perm(
            "contabilidad.delete_gastoretencioncuentacontable"
        ):
            error = GastoRetencionCuentaContablePermissionError(action="eliminar")
            return Response(error.detail, status=error.status_code)

        try:
            registro = self.get_object()
        except (NotFound, Http404):
            error = GastoRetencionCuentaContableNoEncontradaError()
            return Response(error.detail, status=error.status_code)

        datos_respuesta = serializar_gasto_retencion_api(registro)
        try:
            GastoRetencionCuentaContableService.eliminar(
                user=request.user,
                registro=registro,
            )
        except (
            GastoRetencionCuentaContablePermissionError,
            GastoRetencionCuentaContableEnUsoError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": ("La retención contable del gasto se eliminó correctamente"),
                "data": datos_respuesta,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        url_path="catalogo",
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.view_gastoretencioncuentacontable"],
                methods=["GET"],
            )
        ],
    )
    def catalogo(self, request):
        try:
            filas = GastoRetencionCuentaContableService.listar_catalogo(
                user=request.user,
                params=request.query_params,
            )
        except GastoRetencionCuentaContablePermissionError as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": "Catálogo de gastos con estado de retención",
                "data": filas,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.gastoretencioncuentacontable_export"],
                methods=["GET"],
            )
        ],
    )
    def exportar(self, request):
        GastoRetencionCuentaContableService.validar_permiso_ver(request.user)
        return exportar_desde_request(
            request,
            GastoRetencionCuentaContable,
            order_by="gasto__nombre",
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.gastoretencioncuentacontable_print"],
                methods=["GET"],
            )
        ],
    )
    def imprimir(self, request):
        GastoRetencionCuentaContableService.validar_permiso_ver(request.user)
        return exportar_desde_request(
            request,
            GastoRetencionCuentaContable,
            order_by="gasto__nombre",
            tipo_export="pdf",
        )


GastoRetencionCuentaContableViewSet.delete_all.url_path = "delete-all"
