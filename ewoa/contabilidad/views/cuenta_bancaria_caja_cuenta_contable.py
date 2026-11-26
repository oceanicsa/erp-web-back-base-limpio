"""API — cuentas bancarias / caja / cuentas contables."""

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
from ewoa.contabilidad.errors.errores_cuenta_bancaria_caja_cuenta_contable import (
    CuentaBancariaCajaCuentaContableDatoRequeridoError,
    CuentaBancariaCajaCuentaContableEnUsoError,
    CuentaBancariaCajaCuentaContableExistenteError,
    CuentaBancariaCajaCuentaContableNoEncontradaError,
    CuentaBancariaCajaCuentaContablePermissionError,
    CuentaBancariaCajaInactivaError,
    CuentaBancariaCajaNoEncontradaError,
)
from ewoa.contabilidad.models.cuenta_bancaria_caja_cuenta_contable import (
    CuentaBancariaCajaCuentaContable,
)
from ewoa.contabilidad.serializers.cuenta_bancaria_caja_cuenta_contable import (
    CuentaBancariaCajaCuentaContableSerializer,
)
from ewoa.contabilidad.services.cuenta_bancaria_caja_cuenta_contable_service import (
    CuentaBancariaCajaCuentaContableService,
)
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.utils.permissions import get_dynamic_permissions


class CuentaBancariaCajaCuentaContableViewSet(
    CustomModelViewSet, viewsets.ModelViewSet
):
    serializer_class = CuentaBancariaCajaCuentaContableSerializer
    service_class = CuentaBancariaCajaCuentaContableService
    permission_error_class = CuentaBancariaCajaCuentaContablePermissionError
    queryset = CuentaBancariaCajaCuentaContable.objects.select_related(
        "cuenta_bancaria_caja__banco_caja",
        "cuenta_contable",
    ).all()
    http_method_names = ["get", "post", "put", "delete", "head", "options"]

    def get_queryset(self):
        queryset = CuentaBancariaCajaCuentaContable.objects.select_related(
            "cuenta_bancaria_caja__banco_caja",
            "cuenta_contable",
        )
        request = getattr(self, "request", None)
        if request is not None and request.query_params.get("ordering"):
            return queryset
        return queryset.order_by(
            "cuenta_bancaria_caja__banco_caja__descripcion",
            "cuenta_bancaria_caja__numero_cuenta",
        )

    def list(self, request, *args, **kwargs):
        try:
            CuentaBancariaCajaCuentaContableService.validar_permiso_ver(
                user=request.user
            )
        except CuentaBancariaCajaCuentaContablePermissionError as error:
            return Response(error.detail, status=error.status_code)

        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(queryset, many=True)
        return Response(
            {
                "message": "Listado de cuentas contables por cuenta bancaria / caja",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def retrieve(self, request, *args, **kwargs):
        try:
            registro = CuentaBancariaCajaCuentaContableService.obtener(
                user=request.user,
                registro_id=int(kwargs["pk"]),
            )
        except CuentaBancariaCajaCuentaContablePermissionError as error:
            return Response(error.detail, status=error.status_code)
        except CuentaBancariaCajaCuentaContableNoEncontradaError as error:
            return Response(error.detail, status=error.status_code)

        serializer = self.get_serializer(registro)
        return Response(
            {
                "message": "Detalle de la configuración de cuenta bancaria / caja",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def create(self, request, *args, **kwargs):
        try:
            registro = CuentaBancariaCajaCuentaContableService.adicionar(
                user=request.user,
                payload=request.data,
            )
        except (
            CuentaBancariaCajaCuentaContablePermissionError,
            CuentaBancariaCajaCuentaContableDatoRequeridoError,
            CuentaBancariaCajaCuentaContableExistenteError,
            CuentaBancariaCajaNoEncontradaError,
            CuentaBancariaCajaInactivaError,
            PlanDeCuentasNoEncontradaError,
            PlanDeCuentasInactivaError,
            PlanDeCuentasTipoMovimientoRequeridaError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        serializer = self.get_serializer(registro)
        return Response(
            {
                "message": (
                    "La cuenta contable se asoció correctamente a la "
                    "cuenta bancaria / caja"
                ),
                "data": serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        try:
            registro = CuentaBancariaCajaCuentaContableService.modificar(
                user=request.user,
                registro_id=int(kwargs["pk"]),
                payload=request.data,
            )
        except CuentaBancariaCajaCuentaContableNoEncontradaError as error:
            return Response(error.detail, status=error.status_code)
        except (
            CuentaBancariaCajaCuentaContablePermissionError,
            CuentaBancariaCajaCuentaContableExistenteError,
            CuentaBancariaCajaNoEncontradaError,
            CuentaBancariaCajaInactivaError,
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
            error = CuentaBancariaCajaCuentaContableNoEncontradaError()
            return Response(error.detail, status=error.status_code)

        datos_respuesta = self.get_serializer(registro).data
        try:
            CuentaBancariaCajaCuentaContableService.eliminar(
                user=request.user,
                registro=registro,
            )
        except (
            CuentaBancariaCajaCuentaContablePermissionError,
            CuentaBancariaCajaCuentaContableEnUsoError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": (
                    "La configuración de cuenta bancaria / caja se eliminó correctamente"
                ),
                "data": datos_respuesta,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.cuentabancariacajacuentacontable_export"],
                methods=["GET"],
            )
        ],
    )
    def exportar(self, request):
        CuentaBancariaCajaCuentaContableService.validar_permiso_ver(request.user)
        return exportar_desde_request(
            request,
            CuentaBancariaCajaCuentaContable,
            order_by="cuenta_bancaria_caja__banco_caja__descripcion",
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.cuentabancariacajacuentacontable_print"],
                methods=["GET"],
            )
        ],
    )
    def imprimir(self, request):
        CuentaBancariaCajaCuentaContableService.validar_permiso_ver(request.user)
        return exportar_desde_request(
            request,
            CuentaBancariaCajaCuentaContable,
            order_by="cuenta_bancaria_caja__banco_caja__descripcion",
            tipo_export="pdf",
        )


CuentaBancariaCajaCuentaContableViewSet.delete_all.url_path = "delete-all"
