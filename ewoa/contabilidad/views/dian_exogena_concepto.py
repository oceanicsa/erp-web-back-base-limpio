"""API — conceptos información exógena DIAN (tenant ERP)."""

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.contabilidad.errors.errores_contabilidad import (
    ContabilidadError,
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
)
from ewoa.contabilidad.errors.errores_exogena_concepto import (
    ExogenaConceptoNoEncontradoError,
    ExogenaConceptoPermissionError,
)
from ewoa.contabilidad.errors.errores_tipo_comprobante import (
    TipoComprobanteInactivoError,
    TipoComprobanteNoEncontradoError,
)
from ewoa.contabilidad.models.dian_exogena import DianExogenaConcepto
from ewoa.contabilidad.serializers.dian_exogena_concepto import (
    DianExogenaConceptoSerializer,
    DianExogenaConceptoTenantUpdateSerializer,
)
from ewoa.contabilidad.services.dian_exogena_concepto_log_service import (
    DianExogenaConceptoLogService,
)
from ewoa.contabilidad.services.dian_exogena_concepto_service import (
    DianExogenaConceptoService,
)
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.utils.permissions import get_dynamic_permissions


class DianExogenaConceptoViewSet(viewsets.GenericViewSet):
    queryset = DianExogenaConcepto.objects.all()
    permission_classes = [DjangoModelPermissions]
    http_method_names = ["get", "put", "head", "options"]

    def list(self, request, *args, **kwargs):
        try:
            resultado = DianExogenaConceptoService.listar(request.user)
            return Response(resultado, status=status.HTTP_200_OK)
        except ExogenaConceptoPermissionError as error:
            return Response(error.detail, status=error.status_code)

    def retrieve(self, request, *args, **kwargs):
        try:
            resultado = DianExogenaConceptoService.obtener_por_id(
                request.user,
                int(kwargs["pk"]),
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            ExogenaConceptoPermissionError,
            ExogenaConceptoNoEncontradoError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    def update(self, request, *args, **kwargs):
        kwargs.pop("partial", False)
        try:
            registro = DianExogenaConceptoService.obtener_o_error(int(kwargs["pk"]))
        except ExogenaConceptoNoEncontradoError as error:
            return Response(error.detail, status=error.status_code)

        input_serializer = DianExogenaConceptoTenantUpdateSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        try:
            registro = DianExogenaConceptoService.modificar_configuracion_tenant(
                user=request.user,
                registro=registro,
                raw_payload=dict(request.data),
            )
        except (
            ExogenaConceptoPermissionError,
            ContabilidadError,
            TipoComprobanteNoEncontradoError,
            TipoComprobanteInactivoError,
            PlanDeCuentasNoEncontradaError,
            PlanDeCuentasInactivaError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        registro = DianExogenaConceptoService.obtener_o_error(registro.pk)
        response_serializer = DianExogenaConceptoSerializer(registro)
        return Response(
            {
                "message": "Concepto actualizado exitosamente",
                "data": response_serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.dianexogenaconcepto_export"],
                methods=["GET"],
            )
        ],
    )
    def exportar(self, request):
        response = exportar_desde_request(
            request,
            DianExogenaConcepto,
            order_by="formato__formato",
            tipo_export="excel",
        )
        if response.status_code == 200:
            DianExogenaConceptoLogService.registrar_exportacion(request)
        return response

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.dianexogenaconcepto_print"],
                methods=["GET"],
            )
        ],
    )
    def imprimir(self, request):
        response = exportar_desde_request(
            request,
            DianExogenaConcepto,
            order_by="formato__formato",
            tipo_export="pdf",
        )
        if response.status_code == 200:
            DianExogenaConceptoLogService.registrar_impresion(request)
        return response
