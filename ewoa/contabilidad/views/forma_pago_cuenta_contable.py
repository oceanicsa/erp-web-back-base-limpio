"""API — formas de pago / cuentas contables."""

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
from ewoa.contabilidad.errors.errores_forma_pago_cuenta_contable import (
    FormaPagoCuentaContableDatoRequeridoError,
    FormaPagoCuentaContableDatosInvalidosError,
    FormaPagoCuentaContableEnUsoError,
    FormaPagoCuentaContableExistenteError,
    FormaPagoCuentaContableNoEncontradaError,
    FormaPagoCuentaContablePermissionError,
)
from ewoa.contabilidad.models.forma_pago_cuenta_contable import (
    CLASES_FORMA_PAGO_PARAMETRIZABLES,
    FormaPagoCuentaContable,
)
from ewoa.contabilidad.serializers.forma_pago_cuenta_contable import (
    FormaPagoCuentaContableSerializer,
)
from ewoa.contabilidad.services.forma_pago_cuenta_contable_service import (
    FormaPagoCuentaContableService,
)
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.inventory.errors.errores_forma_pago import (
    FormaPagoInactiveError,
    FormaPagoNotFoundError,
)
from ewoa.utils.permissions import get_dynamic_permissions


class FormaPagoCuentaContableViewSet(CustomModelViewSet, viewsets.ModelViewSet):
    serializer_class = FormaPagoCuentaContableSerializer
    service_class = FormaPagoCuentaContableService
    permission_error_class = FormaPagoCuentaContablePermissionError
    queryset = FormaPagoCuentaContable.objects.select_related(
        "forma_pago",
        "cuenta_contable",
    ).all()
    http_method_names = ["get", "post", "put", "delete", "head", "options"]

    def get_queryset(self):
        queryset = FormaPagoCuentaContable.objects.select_related(
            "forma_pago",
            "cuenta_contable",
        ).filter(clase_documento__in=CLASES_FORMA_PAGO_PARAMETRIZABLES)
        request = getattr(self, "request", None)
        if request is not None and request.query_params.get("ordering"):
            return queryset
        return queryset.order_by(
            "forma_pago__descripcion",
            "clase_documento",
        )

    def list(self, request, *args, **kwargs):
        try:
            FormaPagoCuentaContableService.validar_permiso_ver(user=request.user)
        except FormaPagoCuentaContablePermissionError as error:
            return Response(error.detail, status=error.status_code)

        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(queryset, many=True)
        return Response(
            {
                "message": "Listado de cuentas contables por forma de pago",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def retrieve(self, request, *args, **kwargs):
        try:
            registro = FormaPagoCuentaContableService.obtener(
                user=request.user,
                registro_id=int(kwargs["pk"]),
            )
        except FormaPagoCuentaContablePermissionError as error:
            return Response(error.detail, status=error.status_code)
        except FormaPagoCuentaContableNoEncontradaError as error:
            return Response(error.detail, status=error.status_code)

        serializer = self.get_serializer(registro)
        return Response(
            {
                "message": "Detalle de la configuración de forma de pago",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def create(self, request, *args, **kwargs):
        try:
            registro = FormaPagoCuentaContableService.adicionar(
                user=request.user,
                payload=request.data,
            )
        except (
            FormaPagoCuentaContablePermissionError,
            FormaPagoCuentaContableDatoRequeridoError,
            FormaPagoCuentaContableExistenteError,
            FormaPagoCuentaContableDatosInvalidosError,
            FormaPagoNotFoundError,
            FormaPagoInactiveError,
            PlanDeCuentasNoEncontradaError,
            PlanDeCuentasInactivaError,
            PlanDeCuentasTipoMovimientoRequeridaError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        serializer = self.get_serializer(registro)
        return Response(
            {
                "message": (
                    "La cuenta contable se asoció correctamente a la forma de pago"
                ),
                "data": serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        try:
            registro = FormaPagoCuentaContableService.modificar(
                user=request.user,
                registro_id=int(kwargs["pk"]),
                payload=request.data,
            )
        except FormaPagoCuentaContableNoEncontradaError as error:
            return Response(error.detail, status=error.status_code)
        except (
            FormaPagoCuentaContablePermissionError,
            FormaPagoCuentaContableExistenteError,
            FormaPagoCuentaContableDatosInvalidosError,
            FormaPagoNotFoundError,
            FormaPagoInactiveError,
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
            error = FormaPagoCuentaContableNoEncontradaError()
            return Response(error.detail, status=error.status_code)

        datos_respuesta = self.get_serializer(registro).data
        try:
            FormaPagoCuentaContableService.eliminar(
                user=request.user,
                registro=registro,
            )
        except (
            FormaPagoCuentaContablePermissionError,
            FormaPagoCuentaContableEnUsoError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": (
                    "La configuración de forma de pago se eliminó correctamente"
                ),
                "data": datos_respuesta,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        url_path="clases-documento",
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.view_formapagocuentacontable"],
                methods=["GET"],
            )
        ],
    )
    def clases_documento(self, request):
        return Response(
            {
                "message": "Tipos de documento disponibles",
                "data": FormaPagoCuentaContableService.listar_clases_documento(),
                "regla_notas_forma_pago": (
                    FormaPagoCuentaContableService.regla_notas_forma_pago()
                ),
                "regla_documento_soporte": (
                    FormaPagoCuentaContableService.regla_documento_soporte()
                ),
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.formapagocuentacontable_export"],
                methods=["GET"],
            )
        ],
    )
    def exportar(self, request):
        FormaPagoCuentaContableService.validar_permiso_ver(request.user)
        return exportar_desde_request(
            request,
            FormaPagoCuentaContable,
            order_by="forma_pago__descripcion",
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.formapagocuentacontable_print"],
                methods=["GET"],
            )
        ],
    )
    def imprimir(self, request):
        FormaPagoCuentaContableService.validar_permiso_ver(request.user)
        return exportar_desde_request(
            request,
            FormaPagoCuentaContable,
            order_by="forma_pago__descripcion",
            tipo_export="pdf",
        )


FormaPagoCuentaContableViewSet.delete_all.url_path = "delete-all"
