from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.importer.models.core import ImportarCoreTipoDeInventario
from ewoa.inventory.errors.errores_tipo_inventario import (
    TipoInventarioAlreadyExistsError,
    TipoInventarioCreateError,
    TipoInventarioDeleteError,
    TipoInventarioInUseError,
    TipoInventarioNotFoundError,
    TipoInventarioPermissionError,
    TipoInventarioRequiredFieldError,
    TipoInventarioUpdateError,
)
from ewoa.inventory.models.tipo_inventario import TipoDeInventario
from ewoa.inventory.serializers.tipo_inventario import TipoDeInventarioSerializer
from ewoa.inventory.services.tipo_inventario_services import TipoInventarioService
from ewoa.utils.permissions import get_dynamic_permissions


class TipoDeInventarioViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = TipoDeInventarioSerializer
    queryset = TipoDeInventario.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion"]
    search_date_fields = ["created_at"]
    import_model = ImportarCoreTipoDeInventario
    service_class = TipoInventarioService

    def list(self, request, *args, **kwargs):
        """Listar tipos de inventario con validación de permisos"""
        try:
            # Validar permisos antes de listar
            TipoInventarioService.validate_permissions(request.user, "read")
            # Si tiene permisos, usar el método por defecto
            return super().list(request, *args, **kwargs)
        except TipoInventarioPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        """Obtener un tipo de inventario específico"""
        try:
            result = TipoInventarioService.get_tipo_inventario_by_id(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            TipoInventarioPermissionError,
            TipoInventarioNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def create(self, request, *args, **kwargs):
        """Crear un nuevo tipo de inventario con validaciones personalizadas"""
        try:
            serializer = TipoDeInventarioSerializer(data=request.data)
            result = TipoInventarioService.create_tipo_inventario(
                request.user, serializer
            )
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            TipoInventarioPermissionError,
            TipoInventarioRequiredFieldError,
            TipoInventarioAlreadyExistsError,
            TipoInventarioCreateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, *args, **kwargs):
        try:
            instance = TipoDeInventario.objects.get(pk=kwargs.get("pk"))
        except TipoDeInventario.DoesNotExist:
            raise TipoInventarioNotFoundError()
        try:
            serializer = TipoDeInventarioSerializer(instance, data=request.data)
            result = TipoInventarioService.update_tipo_inventario(
                request.user, kwargs.get("pk"), serializer
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            TipoInventarioPermissionError,
            TipoInventarioRequiredFieldError,
            TipoInventarioNotFoundError,
            TipoInventarioAlreadyExistsError,
            TipoInventarioUpdateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, *args, **kwargs):
        """Eliminar un tipo de inventario"""
        try:
            result = TipoInventarioService.delete_tipo_inventario(
                request.user, kwargs.get("pk")
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            TipoInventarioPermissionError,
            TipoInventarioNotFoundError,
            TipoInventarioInUseError,
            TipoInventarioDeleteError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    # 1. Exportar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.view_tipodeinventario"], methods=["GET"]
            )
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, TipoDeInventario, tipo_export="excel")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.view_tipodeinventario"], methods=["GET"]
            )
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, TipoDeInventario)

    # 2. Campos importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.view_tipodeinventario"], methods=["GET"]
            )
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    # 3. Excel con campos para importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.view_tipodeinventario"], methods=["GET"]
            )
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    # 4. Importar.
    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.add_tipodeinventario"], methods=["POST"]
            )
        ],
    )
    def importar(self, request):
        return self._importar(request)
