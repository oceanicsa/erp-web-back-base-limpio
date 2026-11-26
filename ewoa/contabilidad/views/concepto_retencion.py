"""
API de consulta ConceptoRetencion en tenant ERP.

Catálogo administrado en erp-web-admin-back y replicado a cada BD empresa.
Solo lectura, exportación e impresión.
"""

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from ewoa.contabilidad.errors.errores_concepto_retencion import (
    ConceptoRetencionAnioInvalidoError,
    ConceptoRetencionNotFoundError,
    ConceptoRetencionPermissionError,
)
from ewoa.contabilidad.models.concepto_retencion import ConceptoRetencion
from ewoa.contabilidad.services.concepto_retencion_service import (
    ConceptoRetencionService,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarFormato, exportar_generico
from ewoa.utils.permissions import get_dynamic_permissions


class ConceptoRetencionViewSet(GenericViewSet):
    """
    Consulta del catálogo oficial de conceptos de retención.

    Base: /api/contabilidad/concepto-retencion/
    """

    queryset = ConceptoRetencion.objects.all()
    permission_classes = [DjangoModelPermissions]
    http_method_names = ["get", "head", "options"]

    @staticmethod
    def _filtros_listado(request):
        anio_raw = request.query_params.get("anio")
        anio = int(anio_raw) if anio_raw not in (None, "") else None
        concepto = request.query_params.get("concepto") or None
        return anio, concepto

    def list(self, request, *args, **kwargs):
        try:
            anio, concepto = self._filtros_listado(request)
            resultado = ConceptoRetencionService.listar(
                request.user, anio=anio, concepto=concepto
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (TypeError, ValueError) as exc:
            raise ConceptoRetencionAnioInvalidoError() from exc
        except ConceptoRetencionPermissionError as error:
            return Response(error.detail, status=error.status_code)

    def retrieve(self, request, *args, **kwargs):
        try:
            resultado = ConceptoRetencionService.obtener_por_id(
                request.user, int(kwargs["pk"])
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            ConceptoRetencionPermissionError,
            ConceptoRetencionNotFoundError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    def _exportar(self, request, *, tipo_export: str):
        try:
            anio, concepto = self._filtros_listado(request)
        except (TypeError, ValueError) as exc:
            raise ConceptoRetencionAnioInvalidoError() from exc

        filtros = {}
        if anio is not None:
            filtros["anio"] = anio
        if concepto and concepto.strip():
            filtros["concepto__icontains"] = concepto.strip()

        columnas = ConceptoRetencion.obtener_columnas_exportar()
        formato = (
            ExportarFormato.EXCEL if tipo_export == "excel" else ExportarFormato.PDF
        )
        return exportar_generico(
            request=request,
            formato=formato,
            modelo=ConceptoRetencion,
            columnas=columnas,
            order_by="-anio",
            **filtros,
        )

    @action(
        detail=False,
        methods=["get"],
        url_path="export",
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.conceptoretencion_export"], methods=["GET"]
            )
        ],
    )
    def export(self, request):
        ConceptoRetencionService.validar_permisos(request.user, "exportar")
        return self._exportar(request, tipo_export="excel")

    @action(
        detail=False,
        methods=["get"],
        url_path="print",
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.conceptoretencion_print"], methods=["GET"]
            )
        ],
    )
    def print_concepto(self, request):
        ConceptoRetencionService.validar_permisos(request.user, "imprimir")
        return self._exportar(request, tipo_export="pdf")
