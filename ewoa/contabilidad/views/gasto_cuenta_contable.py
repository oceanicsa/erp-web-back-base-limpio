"""
API — gastos / cuentas contables (HU-04).
"""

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
from ewoa.contabilidad.errors.errores_gasto_cuenta_contable import (
    GastoCuentaContableDatoRequeridoError,
    GastoCuentaContableDatosInvalidosError,
    GastoCuentaContableEnUsoError,
    GastoCuentaContableExistenteError,
    GastoCuentaContableNoEncontradaError,
    GastoCuentaContablePermissionError,
    GastoImpuestoConsumoNoConfiguradoError,
    GastoImpuestoIbuaNoConfiguradoError,
    GastoImpuestoIcuiNoConfiguradoError,
)
from ewoa.contabilidad.models.gasto_cuenta_contable import GastoCuentaContable
from ewoa.contabilidad.serializers.gasto_cuenta_contable import (
    GastoCuentaContableSerializer,
    GastoImpuestoConsumoCuentaContableSerializer,
    GastoImpuestoIbuaCuentaContableSerializer,
    GastoImpuestoIcuiCuentaContableSerializer,
)
from ewoa.contabilidad.services.gasto_cuenta_contable_service import (
    GastoCuentaContableService,
    GastoImpuestoConsumoCuentaContableService,
    GastoImpuestoIbuaCuentaContableService,
    GastoImpuestoIcuiCuentaContableService,
)
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.inventory.errors.errores_gasto import GastoNotFoundError
from ewoa.utils.permissions import get_dynamic_permissions

_ERRORES_ESCRITURA = (
    GastoCuentaContablePermissionError,
    GastoCuentaContableDatoRequeridoError,
    GastoCuentaContableExistenteError,
    GastoCuentaContableDatosInvalidosError,
    GastoNotFoundError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasInactivaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)


class GastoCuentaContableViewSet(  # pylint: disable=too-many-ancestors
    CustomModelViewSet,
    viewsets.ModelViewSet,
):
    serializer_class = GastoCuentaContableSerializer
    service_class = GastoCuentaContableService
    permission_error_class = GastoCuentaContablePermissionError
    queryset = GastoCuentaContable.objects.select_related(
        "gasto",
        "gasto__categoria",
        "cuenta_contable_gasto",
        "cuenta_contable_iva",
        "cuenta_contable_contrapartida",
    ).all()
    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options"]

    def get_queryset(self):
        queryset = GastoCuentaContable.objects.select_related(
            "gasto",
            "gasto__categoria",
            "cuenta_contable_gasto",
            "cuenta_contable_iva",
            "cuenta_contable_contrapartida",
        )
        request = getattr(self, "request", None)
        if request is not None and request.query_params.get("ordering"):
            return queryset
        return queryset.order_by("gasto__nombre", "gasto__codigo")

    def list(self, request, *args, **kwargs):
        try:
            GastoCuentaContableService.validar_permiso_ver(user=request.user)
        except GastoCuentaContablePermissionError as error:
            return Response(error.detail, status=error.status_code)

        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(queryset, many=True)
        return Response(
            {
                "message": "Listado de cuentas contables por gasto",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def retrieve(self, request, *args, **kwargs):
        try:
            registro = GastoCuentaContableService.obtener(
                user=request.user,
                registro_id=int(kwargs["pk"]),
            )
        except GastoCuentaContablePermissionError as error:
            return Response(error.detail, status=error.status_code)
        except GastoCuentaContableNoEncontradaError as error:
            return Response(error.detail, status=error.status_code)

        serializer = self.get_serializer(registro)
        return Response(
            {
                "message": "Detalle de la configuración contable del gasto",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def create(self, request, *args, **kwargs):
        try:
            registro = GastoCuentaContableService.adicionar(
                user=request.user,
                payload=request.data,
            )
        except _ERRORES_ESCRITURA as error:
            return Response(error.detail, status=error.status_code)

        serializer = self.get_serializer(registro)
        return Response(
            {
                "message": ("La cuenta contable se asoció correctamente al gasto"),
                "data": serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        try:
            registro = GastoCuentaContableService.modificar(
                user=request.user,
                registro_id=int(kwargs["pk"]),
                payload=request.data,
            )
        except GastoCuentaContableNoEncontradaError as error:
            return Response(error.detail, status=error.status_code)
        except _ERRORES_ESCRITURA as error:
            return Response(error.detail, status=error.status_code)

        serializer = self.get_serializer(registro)
        return Response(
            {
                "message": "La cuenta contable del gasto se actualizó correctamente",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        try:
            registro = self.get_object()
        except (NotFound, Http404):
            error = GastoCuentaContableNoEncontradaError()
            return Response(error.detail, status=error.status_code)

        datos_respuesta = self.get_serializer(registro).data
        try:
            GastoCuentaContableService.eliminar(
                user=request.user,
                registro=registro,
            )
        except (
            GastoCuentaContablePermissionError,
            GastoCuentaContableEnUsoError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": (
                    "La configuración contable del gasto se eliminó correctamente"
                ),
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
                ["contabilidad.view_gastocuentacontable"],
                methods=["GET"],
            )
        ],
    )
    def catalogo(self, request):
        """
        Semáforo: todos los gastos del catálogo con/sin regla contable.
        """
        try:
            filas = GastoCuentaContableService.listar_catalogo(
                user=request.user,
                params=request.query_params,
            )
        except GastoCuentaContablePermissionError as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": "Catálogo de gastos con estado de configuración contable",
                "data": filas,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get", "put", "patch", "delete"],
        url_path="impuesto-consumo",
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.view_gastocuentacontable"],
                methods=["GET", "PUT", "PATCH", "DELETE"],
            )
        ],
    )
    def impuesto_consumo(self, request):
        """RN-13: cuenta global única de impuesto al consumo.

        Los permisos de escritura se validan en el servicio
        (add/change/delete_gastocuentacontable).
        """
        if request.method == "GET":
            try:
                registro = GastoImpuestoConsumoCuentaContableService.obtener(
                    user=request.user
                )
            except (
                GastoCuentaContablePermissionError,
                GastoImpuestoConsumoNoConfiguradoError,
            ) as error:
                return Response(error.detail, status=error.status_code)
            return Response(
                {
                    "message": "Cuenta contable global de impuesto al consumo",
                    "data": GastoImpuestoConsumoCuentaContableSerializer(registro).data,
                },
                status=status.HTTP_200_OK,
            )

        if request.method == "DELETE":
            try:
                GastoImpuestoConsumoCuentaContableService.eliminar(user=request.user)
            except GastoCuentaContablePermissionError as error:
                return Response(error.detail, status=error.status_code)
            return Response(
                {
                    "message": (
                        "La cuenta de impuesto al consumo se eliminó correctamente"
                    ),
                    "data": None,
                },
                status=status.HTTP_200_OK,
            )

        try:
            registro = GastoImpuestoConsumoCuentaContableService.guardar(
                user=request.user,
                payload=request.data,
            )
        except (
            GastoCuentaContablePermissionError,
            GastoCuentaContableDatoRequeridoError,
            PlanDeCuentasNoEncontradaError,
            PlanDeCuentasInactivaError,
            PlanDeCuentasTipoMovimientoRequeridaError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": ("La cuenta de impuesto al consumo se guardó correctamente"),
                "data": GastoImpuestoConsumoCuentaContableSerializer(registro).data,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get", "put", "patch", "delete"],
        url_path="impuesto-icui",
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.view_gastocuentacontable"],
                methods=["GET", "PUT", "PATCH", "DELETE"],
            )
        ],
    )
    def impuesto_icui(self, request):
        return self._accion_impuesto_global_gasto(
            request,
            servicio=GastoImpuestoIcuiCuentaContableService,
            serializer=GastoImpuestoIcuiCuentaContableSerializer,
            errores_no_config=(GastoImpuestoIcuiNoConfiguradoError,),
            mensaje_get="Cuenta contable global de ICUI en gastos",
            mensaje_save="La cuenta de ICUI en gastos se guardó correctamente",
            mensaje_delete="La cuenta de ICUI en gastos se eliminó correctamente",
        )

    @action(
        detail=False,
        methods=["get", "put", "patch", "delete"],
        url_path="impuesto-ibua",
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.view_gastocuentacontable"],
                methods=["GET", "PUT", "PATCH", "DELETE"],
            )
        ],
    )
    def impuesto_ibua(self, request):
        return self._accion_impuesto_global_gasto(
            request,
            servicio=GastoImpuestoIbuaCuentaContableService,
            serializer=GastoImpuestoIbuaCuentaContableSerializer,
            errores_no_config=(GastoImpuestoIbuaNoConfiguradoError,),
            mensaje_get="Cuenta contable global de IBUA en gastos",
            mensaje_save="La cuenta de IBUA en gastos se guardó correctamente",
            mensaje_delete="La cuenta de IBUA en gastos se eliminó correctamente",
        )

    def _accion_impuesto_global_gasto(  # pylint: disable=too-many-arguments
        self,
        request,
        *,
        servicio,
        serializer,
        errores_no_config,
        mensaje_get,
        mensaje_save,
        mensaje_delete,
    ):
        if request.method == "GET":
            try:
                registro = servicio.obtener(user=request.user)
            except (GastoCuentaContablePermissionError, *errores_no_config) as error:
                return Response(error.detail, status=error.status_code)
            return Response(
                {"message": mensaje_get, "data": serializer(registro).data},
                status=status.HTTP_200_OK,
            )

        if request.method == "DELETE":
            try:
                servicio.eliminar(user=request.user)
            except GastoCuentaContablePermissionError as error:
                return Response(error.detail, status=error.status_code)
            return Response(
                {"message": mensaje_delete, "data": None},
                status=status.HTTP_200_OK,
            )

        try:
            registro = servicio.guardar(user=request.user, payload=request.data)
        except (
            GastoCuentaContablePermissionError,
            GastoCuentaContableDatoRequeridoError,
            PlanDeCuentasNoEncontradaError,
            PlanDeCuentasInactivaError,
            PlanDeCuentasTipoMovimientoRequeridaError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {"message": mensaje_save, "data": serializer(registro).data},
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.gastocuentacontable_export"],
                methods=["GET"],
            )
        ],
    )
    def exportar(self, request):
        GastoCuentaContableService.validar_permiso_ver(request.user)
        return exportar_desde_request(
            request,
            GastoCuentaContable,
            order_by="gasto__nombre",
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.gastocuentacontable_print"],
                methods=["GET"],
            )
        ],
    )
    def imprimir(self, request):
        GastoCuentaContableService.validar_permiso_ver(request.user)
        return exportar_desde_request(
            request,
            GastoCuentaContable,
            order_by="gasto__nombre",
            tipo_export="pdf",
        )


GastoCuentaContableViewSet.delete_all.url_path = "delete-all"
