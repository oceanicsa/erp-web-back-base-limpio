"""API — consulta de formatos información exógena DIAN (tenant ERP)."""

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from ewoa.contabilidad.errors.errores_exogena_formato import (
    ExogenaFormatoNoEncontradoError,
    ExogenaFormatoPermissionError,
)
from ewoa.contabilidad.models.dian_exogena import DianExogenaFormato
from ewoa.contabilidad.services.dian_exogena_formato_log_service import (
    DianExogenaFormatoLogService,
)
from ewoa.contabilidad.services.dian_exogena_formato_service import (
    DianExogenaFormatoService,
)
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.utils.permissions import get_dynamic_permissions


class DianExogenaFormatoViewSet(GenericViewSet):
    queryset = DianExogenaFormato.objects.all()
    permission_classes = [DjangoModelPermissions]
    http_method_names = ["get", "head", "options"]

    def list(self, request, *args, **kwargs):
        try:
            resultado = DianExogenaFormatoService.listar(request.user)
            return Response(resultado, status=status.HTTP_200_OK)
        except ExogenaFormatoPermissionError as error:
            return Response(error.detail, status=error.status_code)

    def retrieve(self, request, *args, **kwargs):
        try:
            resultado = DianExogenaFormatoService.obtener_por_id(
                request.user,
                int(kwargs["pk"]),
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            ExogenaFormatoPermissionError,
            ExogenaFormatoNoEncontradoError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.dianexogenaformato_export"],
                methods=["GET"],
            )
        ],
    )
    def exportar(self, request):
        response = exportar_desde_request(
            request,
            DianExogenaFormato,
            order_by="formato",
            tipo_export="excel",
        )
        if response.status_code == 200:
            DianExogenaFormatoLogService.registrar_exportacion(request)
        return response

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.dianexogenaformato_print"],
                methods=["GET"],
            )
        ],
    )
    def imprimir(self, request):
        response = exportar_desde_request(
            request,
            DianExogenaFormato,
            order_by="formato",
            tipo_export="pdf",
        )
        if response.status_code == 200:
            DianExogenaFormatoLogService.registrar_impresion(request)
        return response
