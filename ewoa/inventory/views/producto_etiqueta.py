"""
Vistas para el modelo ProductoEtiqueta
"""

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.inventory.errors.errores_producto_etiqueta import (
    ProductoEtiquetaAlreadyExistsError,
    ProductoEtiquetaCreateError,
    ProductoEtiquetaDeleteError,
    ProductoEtiquetaInUseError,
    ProductoEtiquetaNotFoundError,
    ProductoEtiquetaPermissionError,
    ProductoEtiquetaRequiredFieldError,
    ProductoEtiquetaUpdateError,
    ProductoEtiquetaValidationError,
)
from ewoa.inventory.mixins.permissions import ProductoEtiquetaPermissionMixin
from ewoa.inventory.mixins.search import SearchMixin
from ewoa.inventory.models.productos import ProductoEtiqueta
from ewoa.inventory.selectors.producto_etiqueta_selectors import (
    ProductoEtiquetaSelector,
)
from ewoa.inventory.serializers.producto_etiqueta import (
    ProductoEtiquetaDisplaySerializer,
    ProductoEtiquetaListSerializer,
    ProductoEtiquetaReadSerializer,
    ProductoEtiquetaSearchSerializer,
    ProductoEtiquetaSerializer,
)
from ewoa.inventory.services.producto_etiqueta_services import ProductoEtiquetaService
from ewoa.utils.permissions import get_dynamic_permissions


class ProductoEtiquetaViewSet(
    ProductoEtiquetaPermissionMixin, SearchMixin, SearchableMixin, CustomModelViewSet
):
    """ViewSet para manejar etiquetas de productos"""

    serializer_class = ProductoEtiquetaSerializer
    queryset = ProductoEtiqueta.objects.all().order_by("etiqueta")
    read_serializer_class = ProductoEtiquetaReadSerializer
    search_fields = ["etiqueta"]
    service_class = ProductoEtiquetaService
    selector_class = ProductoEtiquetaSelector

    def get_serializer_class(self):
        """Retornar el serializer apropiado según la acción"""
        if self.action in ["list", "retrieve"]:
            return ProductoEtiquetaListSerializer
        elif self.action == "search_display_name":
            return ProductoEtiquetaDisplaySerializer
        return self.serializer_class

    @action(detail=False, methods=["get"])
    def search_display_name(self, request):
        """Búsqueda específica para search_display_name que busca por etiqueta"""
        return self.perform_search_optimized(request, search_field="search")

    def create(self, request):
        """Crear nueva etiqueta de producto"""
        try:
            serializer = self.get_serializer(data=request.data)
            result = self.service_class.create_etiqueta(request.user, serializer)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            ProductoEtiquetaCreateError,
            ProductoEtiquetaAlreadyExistsError,
            ProductoEtiquetaPermissionError,
            ProductoEtiquetaValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, *args, **kwargs):
        """Obtener etiqueta por ID"""
        try:
            etiqueta_id = kwargs.get("pk")
            result = self.service_class.get_etiqueta_by_id(request.user, etiqueta_id)
            return Response(result, status=status.HTTP_200_OK)
        except (
            ProductoEtiquetaNotFoundError,
            ProductoEtiquetaValidationError,
            ProductoEtiquetaPermissionError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request):
        """Listar etiquetas de productos"""
        try:
            search = request.query_params.get("search", "")
            result = self.service_class.get_etiquetas_list(request.user, search)
            return Response(result, status=status.HTTP_200_OK)
        except (
            ProductoEtiquetaValidationError,
            ProductoEtiquetaPermissionError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, *args, **kwargs):
        """Actualizar etiqueta existente"""
        try:
            etiqueta_id = kwargs.get("pk")
            serializer = self.get_serializer(data=request.data)
            result = self.service_class.update_etiqueta(
                request.user, etiqueta_id, serializer
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            ProductoEtiquetaUpdateError,
            ProductoEtiquetaNotFoundError,
            ProductoEtiquetaAlreadyExistsError,
            ProductoEtiquetaPermissionError,
            ProductoEtiquetaValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, *args, **kwargs):
        """Eliminar etiqueta"""
        try:
            etiqueta_id = kwargs.get("pk")
            result = self.service_class.delete_etiqueta(request.user, etiqueta_id)
            return Response(result, status=status.HTTP_200_OK)
        except (
            ProductoEtiquetaDeleteError,
            ProductoEtiquetaNotFoundError,
            ProductoEtiquetaInUseError,
            ProductoEtiquetaPermissionError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(detail=False, methods=["get"])
    def buscar(self, request):
        """Buscar etiquetas por término"""
        try:
            search_serializer = ProductoEtiquetaSearchSerializer(
                data=request.query_params
            )
            search_serializer.is_valid(raise_exception=True)

            search_term = search_serializer.validated_data.get("search", "")
            result = self.service_class.get_etiquetas_list(request.user, search_term)
            return Response(result, status=status.HTTP_200_OK)
        except (
            ProductoEtiquetaValidationError,
            ProductoEtiquetaPermissionError,
        ) as e:
            return Response(e.detail, status=e.status_code)
