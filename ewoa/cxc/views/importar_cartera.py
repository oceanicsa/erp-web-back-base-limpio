"""
Endpoints de importación de cartera CxC.
"""

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from ewoa.core.models.mixins import (
    obtener_excel_base_de_campos,
    serializar_titulos_campos_importar,
)
from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.importer.models.cartera import ImportarCarteraCxc
from ewoa.inventory.services.importar_cartera_service import (
    ImportarCarteraError,
    ImportarCarteraService,
)
from ewoa.utils.permissions import get_dynamic_permissions


class ImportarCarteraCxcViewSet(GenericViewSet):
    """
    Plantilla e importación Excel de cartera CxC (saldo inicial).
    """

    import_model = ImportarCarteraCxc
    permission_classes = [
        get_dynamic_permissions(["cxc.add_documentocxc"], methods=["GET", "POST"])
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
                ImportarCarteraService.procesar_archivo(
                    request=request,
                    import_model=self.import_model,
                    modulo="cxc",
                )
            )
        except ImportarCarteraError as exc:
            return Response(exc.detail, status=exc.status_code)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

        if not success and error_response:
            return Response(error_response, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "message": "Proceso de importación finalizada",
                "data": contadores,
            },
            status=status.HTTP_200_OK,
        )
