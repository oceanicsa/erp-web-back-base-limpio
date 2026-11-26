"""
Endpoints de importación de saldos de cuentas contables.
"""

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from ewoa.contabilidad.errors.errores_importar_saldos_contabilidad import (
    ImportarSaldosContabilidadError,
)
from ewoa.contabilidad.services.importar_saldos_contabilidad_service import (
    ImportarSaldosContabilidadService,
)
from ewoa.core.models.mixins import (
    obtener_excel_base_de_campos,
    serializar_titulos_campos_importar,
)
from ewoa.importer.models.saldos_contabilidad import ImportarSaldosContabilidad
from ewoa.utils.permissions import get_dynamic_permissions


class ImportarSaldosContabilidadViewSet(GenericViewSet):
    """
    Plantilla e importación Excel de saldos de cuentas contables.
    """

    import_model = ImportarSaldosContabilidad
    permission_classes = [
        get_dynamic_permissions(
            ["contabilidad.add_documentoct"], methods=["GET", "POST"]
        )
    ]

    @action(detail=False, methods=["get"], url_path="obtener-campos-importar")
    def obtener_campos_importar(self, request):
        campos = self.import_model().destination_model().obtener_campos_importar()
        return Response({"fields": serializar_titulos_campos_importar(campos)})

    @action(detail=False, methods=["get"], url_path="obtener-excel-base-importar")
    def obtener_excel_base_importar(self, request):
        modelo = self.import_model().destination_model()
        campos = modelo.obtener_campos_importar()
        return obtener_excel_base_de_campos(
            campos,
            modelo._meta.verbose_name,
            modelo_cls=modelo,
            request=request,
        )

    @action(detail=False, methods=["post"], url_path="importar")
    def importar(self, request):
        try:
            success, error_response, contadores = (
                ImportarSaldosContabilidadService.procesar_archivo(
                    request=request,
                    import_model=self.import_model,
                )
            )
        except ImportarSaldosContabilidadError as exc:
            return Response(exc.detail, status=exc.status_code)

        if not success and error_response:
            return Response(error_response, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "message": "Proceso de importación finalizado",
                "data": contadores,
            },
            status=status.HTTP_200_OK,
        )
