"""Acciones exportar e imprimir para listados de nómina."""

from rest_framework.decorators import action

from ewoa.core.utils.exporter_excel_pdf import exportar_informe


class ExportarListadoMixin:
    def columnas_y_filas(self, request):
        raise NotImplementedError

    def _responder_listado(self, request, tipo: str):
        header, filename, columnas, filas = self.columnas_y_filas(request)
        return exportar_informe(
            tipo, header, filename, columnas, filas, request=request
        )

    @action(detail=False, methods=["get"])
    def exportar(self, request):
        return self._responder_listado(request, "excel")

    @action(detail=False, methods=["get"])
    def imprimir(self, request):
        return self._responder_listado(request, "pdf")
