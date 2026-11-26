from django_filters import rest_framework as rf_filters
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.importer.models.inventory import ImportarInventoryMedioDePago
from ewoa.inventory.models.forma_pago import MedioPagoDian
from ewoa.inventory.models.medio_pago import MedioDePago
from ewoa.inventory.serializers.medio_pago import (
    MedioDePagoSerializer,
    MedioPagoDianSerializer,
)
from ewoa.utils.permissions import get_dynamic_permissions


class MedioDePagoViewSet(CustomModelViewSet, SearchableMixin, viewsets.ModelViewSet):
    serializer_class = MedioDePagoSerializer
    queryset = MedioDePago.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["codigo", "descripcion"]
    import_model = ImportarInventoryMedioDePago

    # 1. Exportar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_mediodepago"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, MedioDePago)

    # 2. Campos importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_mediodepago"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    # 3. Excel con campos para importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_mediodepago"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    # 4. Importar.
    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["core.add_mediodepago"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)


class MedioPagoDianViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = MedioPagoDianSerializer
    queryset = MedioPagoDian.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
