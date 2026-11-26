from django.db.models import Q
from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.errors.errores_vendedor import (
    VendedorAlreadyExistsError,
    VendedorCreateError,
    VendedorDeleteError,
    VendedorInUseError,
    VendedorNotFoundError,
    VendedorPermissionError,
    VendedorRequiredFieldError,
    VendedorUpdateError,
    VendedorValidationError,
)
from ewoa.common.models.vendedor import Vendedores
from ewoa.common.serializers.vendedor import (
    VendedorDisplaySerializer,
    VendedorSerializer,
)
from ewoa.common.services.vendedor_services import VendedorService
from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.importer.models.core import ImportarCoreVendedor
from ewoa.utils.permissions import get_dynamic_permissions


class VendedorViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = VendedorSerializer
    queryset = Vendedores.objects.all()
    permission_classes = [DjangoModelPermissions]

    @staticmethod
    def _query_param_truthy(value) -> bool:
        if value is None:
            return False
        return str(value).lower() in ("1", "true", "t", "yes", "y")

    def get_queryset(self):
        qs = super().get_queryset()
        # En listados de selección (autocomplete) solo activos por defecto.
        # El list paginado (/vendedores/?page=...) incluye activos e inactivos.
        if self.action in (
            "search",
            "search_display_name",
            "listar_display_name",
            "all_display_name",
        ):
            params = getattr(self.request, "query_params", {})
            activo_raw = params.get("activo")
            if activo_raw is not None:
                qs = qs.filter(activo=self._query_param_truthy(activo_raw))
            elif not self._query_param_truthy(params.get("include_inactivos")):
                qs = qs.filter(activo=True)
        return qs

    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["nombre", "identificacion"]
    search_date_fields = ["created_at"]
    import_model = ImportarCoreVendedor
    service_class = VendedorService

    def create(self, request, *args, **kwargs):
        """Crear un nuevo Vendedor con validaciones personalizadas"""
        try:
            serializer = VendedorSerializer(data=request.data)
            result = VendedorService.create_vendedor(request.user, serializer)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            VendedorPermissionError,
            VendedorRequiredFieldError,
            VendedorAlreadyExistsError,
            VendedorCreateError,
            VendedorValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, *args, **kwargs):
        """Actualizar un Vendedor existente"""
        try:
            instance = Vendedores.objects.get(pk=kwargs.get("pk"))
        except Vendedores.DoesNotExist:
            raise VendedorNotFoundError(kwargs.get("pk"))

        try:
            partial = kwargs.get("partial", False)
            serializer = VendedorSerializer(
                instance, data=request.data, partial=partial
            )
            result = VendedorService.update_vendedor(
                request.user, kwargs.get("pk"), serializer
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            VendedorPermissionError,
            VendedorAlreadyExistsError,
            VendedorUpdateError,
            VendedorNotFoundError,
            VendedorValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, *args, **kwargs):
        """Eliminar un Vendedor"""
        try:
            result = VendedorService.delete_vendedor(request.user, kwargs.get("pk"))
            return Response(result, status=status.HTTP_200_OK)
        except (
            VendedorPermissionError,
            VendedorNotFoundError,
            VendedorDeleteError,
            VendedorInUseError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """Listar vendedores con validación de permisos"""
        try:
            # Validar permisos antes de listar
            VendedorService.validate_permissions(request.user, "read")
            # Si tiene permisos, usar el método por defecto
            return super().list(request, *args, **kwargs)
        except VendedorPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        """Obtener un vendedor específico"""
        try:
            result = VendedorService.get_vendedor_by_id(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            VendedorPermissionError,
            VendedorNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_vendedores"], methods=["GET"])
        ],
    )
    def search(self, request):
        """
        Búsqueda de vendedores por nombre e identificación.
        Utiliza unaccent para ignorar acentos y tildes.
        El SearchableMixin ya aplica el filtro en get_queryset() cuando hay
        un parámetro 'search' en query_params.
        """
        queryset = self.get_queryset()

        # Aplicar paginación si está configurada
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    # 1. Exportar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_vendedores"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, Vendedores, tipo_export="excel", order_by="nombre"
        )

    # 1. Imprimir.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_vendedores"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, Vendedores, order_by="nombre")

    # 2. Campos importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_vendedores"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    # 3. Excel con campos para importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_vendedores"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    # 4. Importar.
    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["common.add_vendedores"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_vendedores"], methods=["GET"])
        ],
    )
    def listar_display_name(self, request):
        queryset = self.get_queryset().all()
        serializer = VendedorDisplaySerializer(queryset, many=True)
        return Response(serializer.data)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_vendedores"], methods=["GET"])
        ],
    )
    def search_display_name(self, request):
        """
        Búsqueda que busca solo por descripcion.
        """
        # Obtener permiso dinámico
        permission_name = self.get_permission_name()
        permission_classes = [
            get_dynamic_permissions([permission_name], methods=["GET"])
        ]

        # Verificar permisos
        for permission_class in permission_classes:
            if not permission_class().has_permission(request, self):
                return Response(
                    {"detail": "No tiene permisos para realizar esta acción."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        search = request.query_params.get("search", None)
        if search:
            # Buscar por nombre o identificación usando un único QuerySet y Q para OR
            base_qs = self.get_queryset()
            queryset = base_qs.filter(
                Q(nombre__icontains=search) | Q(identificacion__icontains=search)
            )

            serializer = VendedorDisplaySerializer(queryset, many=True)

            return Response(serializer.data)

        return Response(
            {"error": "Parámetro 'search' es requerido"},
            status=status.HTTP_400_BAD_REQUEST,
        )
