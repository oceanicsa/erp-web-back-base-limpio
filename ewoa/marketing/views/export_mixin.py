"""Acciones estándar de exportación PDF/Excel para listados de marketing."""

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.core.utils.exporter_excel_pdf import exportar_queryset_desde_request


class MarketingExportMixin:
    """Agrega ``exportar`` e ``imprimir`` al ViewSet usando columnas del modelo."""

    export_order_by = "-created_at"
    export_permiso_view: str = ""

    def _permiso_exportacion(self) -> str:
        if self.export_permiso_view:
            return self.export_permiso_view
        meta = self.queryset.model._meta
        if meta.app_label == "marketing":
            return "marketing.marketing_export"
        return f"{meta.app_label}.view_{meta.model_name}"

    def _validar_permiso_exportacion(self, request):
        permiso = self._permiso_exportacion()
        if not request.user.has_perm(permiso):
            return Response(
                {"detail": "No tiene permiso para exportar este listado."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return None

    def _queryset_exportacion(self):
        """Misma búsqueda, filtros y orden que el listado en pantalla."""
        return self.filter_queryset(self.get_queryset())

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[DjangoModelPermissions],
    )
    def exportar(self, request):
        denegado = self._validar_permiso_exportacion(request)
        if denegado is not None:
            return denegado
        return exportar_queryset_desde_request(
            request,
            self._queryset_exportacion(),
            self.queryset.model,
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[DjangoModelPermissions],
    )
    def imprimir(self, request):
        denegado = self._validar_permiso_exportacion(request)
        if denegado is not None:
            return denegado
        return exportar_queryset_desde_request(
            request,
            self._queryset_exportacion(),
            self.queryset.model,
            tipo_export="pdf",
        )
