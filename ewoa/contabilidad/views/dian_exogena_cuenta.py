"""API — cuentas concepto información exógena DIAN (tenant ERP)."""

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.contabilidad.errors.errores_contabilidad import (
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
)
from ewoa.contabilidad.errors.errores_exogena_concepto import (
    ExogenaConceptoInactivoError,
    ExogenaConceptoNoEncontradoError,
)
from ewoa.contabilidad.errors.errores_exogena_cuenta import (
    ExogenaCuentaDatoRequeridoError,
    ExogenaCuentaExistenteError,
    ExogenaCuentaNoEncontradaError,
    ExogenaCuentaPermissionError,
)
from ewoa.contabilidad.models.dian_exogena import DianExogenaCuentaContable
from ewoa.contabilidad.serializers.dian_exogena_cuenta import (
    DianExogenaCuentaContableSerializer,
)
from ewoa.contabilidad.services.dian_exogena_cuenta_log_service import (
    DianExogenaCuentaContableLogService,
)
from ewoa.contabilidad.services.dian_exogena_cuenta_service import (
    DianExogenaCuentaContableService,
)
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.utils.permissions import get_dynamic_permissions


class DianExogenaCuentaContableViewSet(CustomModelViewSet, viewsets.GenericViewSet):
    queryset = DianExogenaCuentaContable.objects.select_related(
        "concepto",
        "cuenta_contable",
    ).all()
    serializer_class = DianExogenaCuentaContableSerializer
    permission_classes = [DjangoModelPermissions]
    permission_error_class = ExogenaCuentaPermissionError
    service_class = DianExogenaCuentaContableService
    http_method_names = ["get", "post", "put", "delete", "head", "options"]

    def list(self, request, *args, **kwargs):
        try:
            resultado = DianExogenaCuentaContableService.listar(request.user)
            return Response(resultado, status=status.HTTP_200_OK)
        except ExogenaCuentaPermissionError as error:
            return Response(error.detail, status=error.status_code)

    def retrieve(self, request, *args, **kwargs):
        try:
            resultado = DianExogenaCuentaContableService.obtener_por_id(
                request.user,
                int(kwargs["pk"]),
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            ExogenaCuentaPermissionError,
            ExogenaCuentaNoEncontradaError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    def create(self, request, *args, **kwargs):
        try:
            registro = DianExogenaCuentaContableService.adicionar(
                user=request.user,
                payload=dict(request.data),
            )
        except (
            ExogenaCuentaPermissionError,
            ExogenaCuentaDatoRequeridoError,
            ExogenaCuentaExistenteError,
            ExogenaConceptoNoEncontradoError,
            ExogenaConceptoInactivoError,
            PlanDeCuentasNoEncontradaError,
            PlanDeCuentasInactivaError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        response_serializer = DianExogenaCuentaContableSerializer(registro)
        return Response(
            {
                "message": "Cuenta Concepto registrada exitosamente",
                "data": response_serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        kwargs.pop("partial", False)
        try:
            registro = DianExogenaCuentaContableService.obtener_o_error(
                int(kwargs["pk"])
            )
        except ExogenaCuentaNoEncontradaError as error:
            return Response(error.detail, status=error.status_code)

        try:
            registro = DianExogenaCuentaContableService.modificar(
                user=request.user,
                registro=registro,
                raw_payload=dict(request.data),
            )
        except (
            ExogenaCuentaPermissionError,
            ExogenaCuentaDatoRequeridoError,
            ExogenaCuentaExistenteError,
            ExogenaConceptoNoEncontradoError,
            ExogenaConceptoInactivoError,
            PlanDeCuentasNoEncontradaError,
            PlanDeCuentasInactivaError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        response_serializer = DianExogenaCuentaContableSerializer(registro)
        return Response(
            {
                "message": "Cuenta Concepto modificada exitosamente",
                "data": response_serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def destroy(self, request, *args, **kwargs):
        try:
            registro = DianExogenaCuentaContableService.obtener_o_error(
                int(kwargs["pk"])
            )
        except ExogenaCuentaNoEncontradaError as error:
            return Response(error.detail, status=error.status_code)

        datos_respuesta = self.get_serializer(registro).data
        try:
            DianExogenaCuentaContableService.eliminar(
                user=request.user,
                registro=registro,
            )
        except ExogenaCuentaPermissionError as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": "Cuenta Concepto eliminada exitosamente",
                "data": datos_respuesta,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.dianexogenacuentacontable_export"],
                methods=["GET"],
            )
        ],
    )
    def exportar(self, request):
        response = exportar_desde_request(
            request,
            DianExogenaCuentaContable,
            order_by="concepto_id",
            tipo_export="excel",
        )
        if response.status_code == 200:
            DianExogenaCuentaContableLogService.registrar_exportacion(request)
        return response

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.dianexogenacuentacontable_print"],
                methods=["GET"],
            )
        ],
    )
    def imprimir(self, request):
        response = exportar_desde_request(
            request,
            DianExogenaCuentaContable,
            order_by="concepto_id",
            tipo_export="pdf",
        )
        if response.status_code == 200:
            DianExogenaCuentaContableLogService.registrar_impresion(request)
        return response


DianExogenaCuentaContableViewSet.delete_all.url_path = "delete-all"
