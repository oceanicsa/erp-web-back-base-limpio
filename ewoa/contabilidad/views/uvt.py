"""
API de consulta UVT en tenant ERP.

Los UVTs se administran en erp-web-admin-back y se replican a cada BD empresa.
Este módulo solo expone lectura, exportación e impresión.
"""

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from ewoa.contabilidad.errors.errores_uvt import UvtNotFoundError, UvtPermissionError
from ewoa.contabilidad.models.uvt import Uvt
from ewoa.contabilidad.services.uvt_service import UvtService
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.utils.permissions import get_dynamic_permissions


class UvtViewSet(GenericViewSet):
    """
    Consulta de UVTs replicados desde admin.

    Base: /api/contabilidad/uvts/
    """

    queryset = Uvt.objects.all()
    permission_classes = [DjangoModelPermissions]
    http_method_names = ["get", "head", "options"]

    def list(self, request, *args, **kwargs):
        try:
            resultado = UvtService.listar(request.user)
            return Response(resultado, status=status.HTTP_200_OK)
        except UvtPermissionError as error:
            return Response(error.detail, status=error.status_code)

    def retrieve(self, request, *args, **kwargs):
        try:
            resultado = UvtService.obtener_por_id(request.user, int(kwargs["pk"]))
            return Response(resultado, status=status.HTTP_200_OK)
        except (UvtPermissionError, UvtNotFoundError) as error:
            return Response(error.detail, status=error.status_code)

    @action(
        detail=False,
        methods=["get"],
        url_path="export",
        permission_classes=[
            get_dynamic_permissions(["contabilidad.uvt_export"], methods=["GET"])
        ],
    )
    def export(self, request):
        UvtService.validar_permisos(request.user, "exportar")
        return exportar_desde_request(
            request,
            Uvt,
            order_by="-anio",
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        url_path="print",
        permission_classes=[
            get_dynamic_permissions(["contabilidad.uvt_print"], methods=["GET"])
        ],
    )
    def print_uvt(self, request):
        UvtService.validar_permisos(request.user, "imprimir")
        return exportar_desde_request(request, Uvt, order_by="-anio")
