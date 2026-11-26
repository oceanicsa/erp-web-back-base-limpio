from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.permissions.plan_permissions import (
    PlanActivoPermission,
    RequireCanCreateBodegaPermission,
)
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.importer.models.inventory import ImportarInventoryBodega
from ewoa.inventory.api.filters import BodegaFilter
from ewoa.inventory.errors.errores_bodega import (
    BodegaCentroCostoNotFoundError,
    BodegaCiudadNotFoundError,
    BodegaCreateError,
    BodegaDeleteError,
    BodegaDuplicateError,
    BodegaInUseError,
    BodegaNotFoundError,
    BodegaPermissionError,
    BodegaRequiredFieldError,
    BodegaUpdateError,
    BodegaValidationError,
)
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.serializers.bodega import BodegaReadSerializer, BodegaSerializer
from ewoa.inventory.services.bodega_services import BodegaService
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import parse_bool_param


class BodegaViewSet(
    SearchableMixin,
    CustomModelViewSet,
):
    serializer_class = BodegaSerializer
    queryset = Bodega.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    filterset_class = BodegaFilter
    pagination_class = CustomPageNumberPagination
    search_fields = [
        "prefijo",
        "descripcion",
        "ciudad__descripcion",
        "centro_costo__descripcion",
    ]
    search_date_fields = ["created_at"]
    display_serializer_class = BodegaReadSerializer
    import_model = ImportarInventoryBodega
    service_class = BodegaService

    def get_serializer_class(self):
        if self.action in ["list", "retrieve", "search"]:
            return self.display_serializer_class
        return self.serializer_class

    def get_permissions(self):
        perms = list(super().get_permissions())
        if self.action == "create":
            perms.extend([PlanActivoPermission(), RequireCanCreateBodegaPermission()])
        return perms

    def create(self, request):
        """Crear nueva bodega."""
        try:
            serializer = BodegaSerializer(data=request.data)
            result = BodegaService.create_bodega(request.user, serializer)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            BodegaPermissionError,
            BodegaRequiredFieldError,
            BodegaDuplicateError,
            BodegaCreateError,
            BodegaValidationError,
            BodegaCentroCostoNotFoundError,
            BodegaCiudadNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, pk=None, partial=False):
        """Actualizar bodega existente."""
        try:
            instance = Bodega.objects.get(pk=pk)
        except Bodega.DoesNotExist:
            raise BodegaNotFoundError()

        try:
            serializer = BodegaSerializer(instance, data=request.data, partial=partial)
            result = BodegaService.update_bodega(request.user, pk, serializer)
            return Response(result, status=status.HTTP_200_OK)
        except (
            BodegaPermissionError,
            BodegaNotFoundError,
            BodegaRequiredFieldError,
            BodegaDuplicateError,
            BodegaUpdateError,
            BodegaValidationError,
            BodegaCentroCostoNotFoundError,
            BodegaCiudadNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def partial_update(self, request, *args, **kwargs):
        """PATCH: actualizar solo los campos enviados."""
        kwargs["partial"] = True
        return self.update(request, *args, **kwargs)

    def destroy(self, request, pk=None):
        """Eliminar bodega."""
        try:
            result = BodegaService.delete_bodega(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            BodegaPermissionError,
            BodegaNotFoundError,
            BodegaInUseError,
            BodegaDeleteError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """Listar bodegas con validación de permisos"""
        try:
            # Validar permisos antes de listar
            BodegaService.validate_permissions(request.user, "read")
            # Si tiene permisos, usar el método por defecto
            return super().list(request, *args, **kwargs)
        except BodegaPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def get_queryset(self):
        """Obtener queryset con filtros opcionales."""
        queryset = super().get_queryset()

        # Filtrar por maneja_existencias si se especifica en los parámetros
        maneja_existencias = self.request.query_params.get("maneja_existencias", None)
        if maneja_existencias is not None:
            # Usar parse_bool_param para conversión consistente
            maneja_existencias_bool = parse_bool_param(maneja_existencias)
            if maneja_existencias_bool is not None:
                queryset = queryset.filter(maneja_existencias=maneja_existencias_bool)

        return queryset

    def retrieve(self, request, pk=None):
        """Obtener bodega por ID."""
        try:
            # Validar que pk sea numérico
            if pk is not None:
                try:
                    pk = int(pk)
                except (ValueError, TypeError):
                    raise BodegaNotFoundError()

            result = BodegaService.get_bodega_by_id(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            BodegaPermissionError,
            BodegaNotFoundError,
            BodegaValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        url_path="search",
        permission_classes=[
            get_dynamic_permissions(["inventory.view_bodega"], methods=["GET"])
        ],
    )
    def search(self, request):
        """Buscar bodegas usando SearchableMixin."""
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_bodega"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, Bodega, tipo_export="excel", order_by="descripcion"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_bodega"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, Bodega, order_by="descripcion")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_bodega"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_bodega"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_bodega"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)
