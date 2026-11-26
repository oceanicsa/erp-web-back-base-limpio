from django_filters import rest_framework as rf_filters
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions

from ewoa.common.views.common import BaseReadOnlyViewSet, CustomPageNumberPagination
from ewoa.core.models.concepto import Concepto
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.serializers.concepto import ConceptoSerializer
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.importer.models.core import ImportarCoreConcepto
from ewoa.utils.permissions import get_dynamic_permissions


class ConceptoViewSet(CustomModelViewSet, SearchableMixin):
    serializer_class = ConceptoSerializer
    queryset = Concepto.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["codigo", "descripcion"]
    import_model = ImportarCoreConcepto

    # 1. Exportar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_concepto"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, Concepto)

    # 2. Campos importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_concepto"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    # 3. Excel con campos para importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_concepto"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    # 4. Importar.
    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["core.add_concepto"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)


class ConceptoReadViewSet(BaseReadOnlyViewSet):
    serializer_class = ConceptoSerializer
    queryset = Concepto.objects.all()
