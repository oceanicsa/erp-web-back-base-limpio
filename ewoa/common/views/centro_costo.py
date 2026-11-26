from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.errors.errores_centro_costo import (
    CentroCostoCreateError,
    CentroCostoDeleteError,
    CentroCostoDuplicateError,
    CentroCostoInUseError,
    CentroCostoNotFoundError,
    CentroCostoPermissionError,
    CentroCostoRequiredFieldError,
    CentroCostoUpdateError,
    CentroCostoValidationError,
)
from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.serializers.centro_costo import CentroDeCostoSerializer
from ewoa.common.services.centro_costo_services import CentroCostoService
from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.importer.models.core import ImportarCoreCentroCosto
from ewoa.utils.permissions import get_dynamic_permissions


class CentroDeCostoViewSet(SearchableMixin, CustomModelViewSet):
    """Viewset para el modelo CentroDeCosto."""

    serializer_class = CentroDeCostoSerializer
    queryset = CentroDeCosto.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion"]
    search_date_fields = ["created_at"]
    import_model = ImportarCoreCentroCosto
    service_class = CentroCostoService

    @staticmethod
    def _query_param_truthy(value) -> bool:
        if value is None:
            return False
        return str(value).lower() in ("1", "true", "t", "yes", "y")

    def get_queryset(self):
        qs = super().get_queryset()
        if self.action not in ("search_display_name", "all_display_name"):
            return qs

        params = getattr(self.request, "query_params", {})
        if self._query_param_truthy(params.get("include_inactivos")):
            return qs

        activo_raw = params.get("activo")
        if activo_raw is not None:
            return qs.filter(activo=self._query_param_truthy(activo_raw))

        return qs.filter(activo=True)

    def create(self, request):
        """Crear nuevo centro de costo."""
        try:
            serializer = CentroDeCostoSerializer(data=request.data)
            result = CentroCostoService.create_centro_costo(request.user, serializer)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            CentroCostoPermissionError,
            CentroCostoRequiredFieldError,
            CentroCostoDuplicateError,
            CentroCostoCreateError,
            CentroCostoValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, pk=None, partial=False):
        """Actualizar centro de costo existente."""
        try:
            instance = CentroDeCosto.objects.get(pk=pk)
        except CentroDeCosto.DoesNotExist:
            raise CentroCostoNotFoundError()

        try:
            serializer = CentroDeCostoSerializer(
                instance, data=request.data, partial=partial
            )
            result = CentroCostoService.update_centro_costo(
                request.user, pk, serializer
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            CentroCostoPermissionError,
            CentroCostoNotFoundError,
            CentroCostoRequiredFieldError,
            CentroCostoDuplicateError,
            CentroCostoUpdateError,
            CentroCostoValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, pk=None):
        """Eliminar centro de costo."""
        try:
            result = CentroCostoService.delete_centro_costo(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            CentroCostoPermissionError,
            CentroCostoNotFoundError,
            CentroCostoInUseError,
            CentroCostoDeleteError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """Listar centros de costo con validación de permisos"""
        try:
            # Validar permisos antes de listar
            CentroCostoService.validate_permissions(request.user, "read")
            # Si tiene permisos, usar el método por defecto
            return super().list(request, *args, **kwargs)
        except CentroCostoPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        """Obtener centro de costo por ID."""
        try:
            result = CentroCostoService.get_centro_costo_by_id(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            CentroCostoPermissionError,
            CentroCostoNotFoundError,
            CentroCostoValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_centrodecosto"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, CentroDeCosto, order_by="descripcion", tipo_export="excel"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_centrodecosto"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, CentroDeCosto, order_by="descripcion")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_centrodecosto"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_centrodecosto"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["common.add_centrodecosto"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)
