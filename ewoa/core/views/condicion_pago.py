from rest_framework import viewsets
from rest_framework.decorators import action

from ewoa.core.models.condicion_pago import CondicionPago
from ewoa.core.serializers.condicion_pago import CondicionPagoSerializer
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.importer.models.core import ImportarCoreCondicionPago
from ewoa.utils.permissions import get_dynamic_permissions


class CondicionPagoViewSet(CustomModelViewSet, viewsets.ModelViewSet):
    serializer_class = CondicionPagoSerializer
    queryset = CondicionPago.objects.all()
    import_model = ImportarCoreCondicionPago

    # 1. Exportar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_condicion_pago"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, CondicionPago)

    # 2. Campos importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_condicion_pago"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    # 3. Excel con campos para importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_condicion_pago"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    # 4. Importar.
    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["core.add_condicion_pago"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)
