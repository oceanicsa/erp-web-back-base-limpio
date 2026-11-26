from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.errors.errores_unidad_medida import (
    UnidadMedidaAlreadyExistsError,
    UnidadMedidaCreateError,
    UnidadMedidaDeleteError,
    UnidadMedidaInUseError,
    UnidadMedidaNotFoundError,
    UnidadMedidaPermissionError,
    UnidadMedidaRequiredFieldError,
    UnidadMedidaUpdateError,
    UnidadMedidaValidationError,
)
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.models.unidad_medida import UnidadDeMedida, UnidadDeMedidaDian
from ewoa.core.serializers.unidad_medida import (
    UnidadDeMedidaDianSerializer,
    UnidadDeMedidaReadSerializer,
    UnidadDeMedidaSerializer,
)
from ewoa.core.services.unidad_medida_services import UnidadMedidaService
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.importer.models.core import ImportarUnidadMedida
from ewoa.utils.permissions import get_dynamic_permissions


class UnidadDeMedidaViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = UnidadDeMedidaSerializer
    queryset = UnidadDeMedida.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["codigo", "descripcion", "dian_unidad__descripcion"]
    search_date_fields = ["created_at"]
    import_model = ImportarUnidadMedida
    service_class = UnidadMedidaService
    display_serializer_class = UnidadDeMedidaReadSerializer

    def filter_queryset(self, queryset):
        queryset = super().filter_queryset(queryset)
        ordering_param = self.request.query_params.get("ordering", "")
        ordering_field = ordering_param.lstrip("-")
        if ordering_field != "descripcion":
            return queryset

        descending = ordering_param.startswith("-")
        return queryset.order_by_descripcion(descending=descending)

    def get_serializer_class(self):
        """Retorna el serializer apropiado según la acción"""
        if self.action in ["list", "retrieve"]:
            return self.display_serializer_class
        return self.serializer_class

    def create(self, request, *args, **kwargs):
        """Crear una nueva Unidad de Medida con validaciones personalizadas"""
        try:
            serializer = UnidadDeMedidaSerializer(data=request.data)
            result = UnidadMedidaService.create_unidad_medida(request.user, serializer)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            UnidadMedidaPermissionError,
            UnidadMedidaRequiredFieldError,
            UnidadMedidaAlreadyExistsError,
            UnidadMedidaValidationError,
            UnidadMedidaCreateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, *args, **kwargs):
        """Actualizar una Unidad de Medida existente"""
        try:
            instance = self.get_object()
            serializer = UnidadDeMedidaSerializer(instance, data=request.data)
            result = UnidadMedidaService.update_unidad_medida(
                request.user, kwargs.get("pk"), serializer
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            UnidadMedidaPermissionError,
            UnidadMedidaRequiredFieldError,
            UnidadMedidaAlreadyExistsError,
            UnidadMedidaValidationError,
            UnidadMedidaUpdateError,
            UnidadMedidaNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, *args, **kwargs):
        """Eliminar una Unidad de Medida"""
        try:
            result = UnidadMedidaService.delete_unidad_medida(
                request.user, kwargs.get("pk")
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            UnidadMedidaPermissionError,
            UnidadMedidaNotFoundError,
            UnidadMedidaDeleteError,
            UnidadMedidaInUseError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """Listar unidades de medida con validación de permisos"""
        try:
            # Validar permisos antes de listar
            UnidadMedidaService.validate_permissions(request.user, "read")
            # Si tiene permisos, usar el método por defecto
            return super().list(request, *args, **kwargs)
        except UnidadMedidaPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        """Obtener una unidad de medida específica"""
        try:
            result = UnidadMedidaService.get_unidad_medida_by_id(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            UnidadMedidaPermissionError,
            UnidadMedidaNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_unidaddemedida"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, UnidadDeMedida, tipo_export="excel")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_unidaddemedida"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, UnidadDeMedida)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_unidaddemedida"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_unidaddemedida"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["core.add_unidaddemedida"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)


class UnidadDeMedidaDianViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = UnidadDeMedidaDianSerializer
    queryset = UnidadDeMedidaDian.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
