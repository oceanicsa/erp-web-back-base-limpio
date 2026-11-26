"""Views — catálogo de gastos y categorías (HU-01)."""

from django.db.models import Q
from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.utils.dynamic_serializers import create_display_serializer
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.inventory.errors.errores_gasto import (
    CategoriaGastoAlreadyExistsError,
    CategoriaGastoInUseError,
    CategoriaGastoNotFoundError,
    CategoriaGastoPermissionError,
    CategoriaGastoRequiredFieldError,
    GastoAlreadyExistsError,
    GastoCatalogoError,
    GastoCategoriaInvalidaError,
    GastoInUseError,
    GastoNotFoundError,
    GastoPermissionError,
    GastoRequiredFieldError,
)
from ewoa.inventory.models.gasto import CategoriaGasto, Gasto
from ewoa.inventory.serializers.gasto import CategoriaGastoSerializer, GastoSerializer
from ewoa.inventory.services.categoria_gasto_services import CategoriaGastoService
from ewoa.inventory.services.gasto_services import GastoService
from ewoa.utils.permissions import get_dynamic_permissions


def _search_display_name_catalogo(viewset, request, *, permission: str):
    permission_classes = [get_dynamic_permissions([permission], methods=["GET"])]
    for permission_class in permission_classes:
        if not permission_class().has_permission(request, viewset):
            return Response(
                {"detail": "No tiene permisos para realizar esta acción."},
                status=status.HTTP_403_FORBIDDEN,
            )

    search = (request.query_params.get("search") or "").strip()
    queryset = viewset.get_queryset()
    if search:
        queryset = queryset.filter(
            Q(codigo__icontains=search) | Q(nombre__icontains=search)
        )

    DisplaySerializer = create_display_serializer(viewset.queryset.model)
    serializer = DisplaySerializer(queryset[:50], many=True)
    return Response(serializer.data, status=status.HTTP_200_OK)


class CategoriaGastoViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = CategoriaGastoSerializer
    queryset = CategoriaGasto.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    filterset_fields = ["activo", "codigo"]
    pagination_class = CustomPageNumberPagination
    search_fields = ["codigo", "nombre"]
    search_date_fields = ["created_at"]
    service_class = CategoriaGastoService
    ordering = ["nombre"]

    def get_queryset(self):
        qs = super().get_queryset()
        activo = self.request.query_params.get("activo")
        if activo not in (None, ""):
            qs = qs.filter(
                activo=str(activo).lower() in ("1", "true", "si", "sí", "yes")
            )
        solo = self.request.query_params.get("solo_seleccionables")
        if str(solo or "").lower() in ("1", "true", "si", "sí"):
            qs = qs.filter(activo=True)
        return qs.order_by("nombre", "id")

    def list(self, request, *args, **kwargs):
        try:
            CategoriaGastoService.validate_permissions(request.user, "read")
            return super().list(request, *args, **kwargs)
        except CategoriaGastoPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        try:
            return Response(
                CategoriaGastoService.get_by_id(request.user, pk),
                status=status.HTTP_200_OK,
            )
        except GastoCatalogoError as e:
            return Response(e.detail, status=e.status_code)

    def create(self, request, *args, **kwargs):
        try:
            result = CategoriaGastoService.create(request.user, request.data)
            return Response(result, status=status.HTTP_201_CREATED)
        except GastoCatalogoError as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, pk=None, partial=False):
        try:
            result = CategoriaGastoService.update(request.user, pk, request.data)
            return Response(result, status=status.HTTP_200_OK)
        except GastoCatalogoError as e:
            return Response(e.detail, status=e.status_code)

    def partial_update(self, request, pk=None):
        return self.update(request, pk=pk, partial=True)

    def destroy(self, request, pk=None):
        try:
            result = CategoriaGastoService.delete(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            CategoriaGastoPermissionError,
            CategoriaGastoNotFoundError,
            CategoriaGastoInUseError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_categoriagasto"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, CategoriaGasto, tipo_export="excel", order_by="nombre"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_categoriagasto"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, CategoriaGasto, order_by="nombre")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[DjangoModelPermissions],
    )
    def search_display_name(self, request):
        return _search_display_name_catalogo(
            self,
            request,
            permission="inventory.view_categoriagasto",
        )


class GastoViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = GastoSerializer
    queryset = Gasto.objects.select_related("categoria").all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    filterset_fields = ["activo", "codigo", "categoria"]
    pagination_class = CustomPageNumberPagination
    search_fields = ["codigo", "nombre", "categoria__nombre"]
    search_date_fields = ["created_at"]
    service_class = GastoService
    ordering = ["nombre"]

    def get_queryset(self):
        qs = super().get_queryset()
        return GastoService.aplicar_filtros_listado(qs, dict(self.request.query_params))

    def list(self, request, *args, **kwargs):
        try:
            GastoService.validate_permissions(request.user, "read")
            return super().list(request, *args, **kwargs)
        except GastoPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        try:
            return Response(
                GastoService.get_by_id(request.user, pk),
                status=status.HTTP_200_OK,
            )
        except GastoCatalogoError as e:
            return Response(e.detail, status=e.status_code)

    def create(self, request, *args, **kwargs):
        try:
            result = GastoService.create(request.user, request.data)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            GastoPermissionError,
            GastoRequiredFieldError,
            GastoAlreadyExistsError,
            GastoCategoriaInvalidaError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, pk=None, partial=False):
        try:
            result = GastoService.update(request.user, pk, request.data)
            return Response(result, status=status.HTTP_200_OK)
        except GastoCatalogoError as e:
            return Response(e.detail, status=e.status_code)

    def partial_update(self, request, pk=None):
        return self.update(request, pk=pk, partial=True)

    def destroy(self, request, pk=None):
        try:
            result = GastoService.delete(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (GastoPermissionError, GastoNotFoundError, GastoInUseError) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_gasto"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, Gasto, tipo_export="excel", order_by="nombre"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_gasto"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, Gasto, order_by="nombre")

    @action(
        detail=False,
        methods=["get"],
        url_path="top-usados",
        permission_classes=[
            get_dynamic_permissions(["inventory.view_gasto"], methods=["GET"])
        ],
    )
    def top_usados(self, request):
        """
        GET /api/inventario/gastos/top-usados/

        Top 10 (o ``?limite=N``) gastos más usados en factura de compra / soporte,
        últimos 2 meses — análogo a ``top_ventas`` de productos en POS.
        """
        try:
            limite = request.query_params.get("limite")
            result = GastoService.obtener_top_usados(request.user, limite=limite)
            return Response(result, status=status.HTTP_200_OK)
        except GastoPermissionError as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[DjangoModelPermissions],
    )
    def search_display_name(self, request):
        return _search_display_name_catalogo(
            self,
            request,
            permission="inventory.view_gasto",
        )
