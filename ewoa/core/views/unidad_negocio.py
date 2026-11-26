from django_filters import rest_framework as rf_filters
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.models.unidad_negocio import UnidadDeNegocio
from ewoa.core.serializers.unidad_negocio import UnidadDeNegocioSerializer
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.utils.permissions import get_dynamic_permissions


class UnidadDeNegocioViewSet(CustomModelViewSet, SearchableMixin):
    serializer_class = UnidadDeNegocioSerializer
    queryset = UnidadDeNegocio.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["codigo", "descripcion"]

    # 1. Exportar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_unidad_de_negocio"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, UnidadDeNegocio)

    # 2. Campos importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_unidad_de_negocio"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    # 3. Excel con campos para importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_unidad_de_negocio"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    # 4. Importar.
    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["core.add_unidad_de_negocio"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)
