from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.views.common import BaseReadOnlyViewSet, CustomPageNumberPagination
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.importer.models.core import ImportarCoreGrupo, ImportarCoreSubgrupo
from ewoa.inventory.errors.errores_grupo import (
    GrupoAlreadyExistsError,
    GrupoCreateError,
    GrupoInUseError,
    GrupoNotFoundError,
    GrupoPermissionError,
    GrupoRequiredFieldError,
    GrupoUpdateError,
)
from ewoa.inventory.errors.errores_subgrupo import (
    SubgrupoAlreadyExistsError,
    SubgrupoCreateError,
    SubgrupoDeleteError,
    SubgrupoInUseError,
    SubgrupoNotFoundError,
    SubgrupoPermissionError,
    SubgrupoRequiredFieldError,
    SubgrupoUpdateError,
    SubgrupoValidationError,
)
from ewoa.inventory.models.grupo import Grupo, Subgrupo
from ewoa.inventory.serializers.grupo import (
    GrupoSerializer,
    SubgrupoReadSerializer,
    SubgrupoSerializer,
)
from ewoa.inventory.services.grupo_services import GrupoService
from ewoa.inventory.services.subgrupo_services import SubgrupoService
from ewoa.inventory.utils.producto_usar_en_facturacion import (
    aplicar_filtro_grupo_usar_en_facturacion_queryset,
    parse_clase_documento_param,
)
from ewoa.utils.permissions import get_dynamic_permissions

# Los errores de Subgrupo ahora se manejan en el servicio


class GrupoViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = GrupoSerializer
    queryset = Grupo.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion"]
    import_model = ImportarCoreGrupo
    search_date_fields = ["created_at"]
    service_class = GrupoService

    def get_queryset(self):
        queryset = super().get_queryset()
        clase_documento = parse_clase_documento_param(
            self.request.query_params.get("clase_documento")
        )
        return aplicar_filtro_grupo_usar_en_facturacion_queryset(
            queryset, clase_documento
        )

    def create(self, request, *args, **kwargs):
        """Crear un nuevo Grupo con validaciones personalizadas"""
        try:
            result = GrupoService.create_grupo(request.user, request.data)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            GrupoPermissionError,
            GrupoRequiredFieldError,
            GrupoAlreadyExistsError,
            GrupoCreateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, *args, **kwargs):
        """Actualizar un Grupo existente"""
        try:
            result = GrupoService.update_grupo(
                request.user, kwargs.get("pk"), request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            GrupoPermissionError,
            GrupoRequiredFieldError,
            GrupoAlreadyExistsError,
            GrupoUpdateError,
            GrupoNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, *args, **kwargs):
        """Eliminar un Grupo"""
        try:
            result = GrupoService.delete_grupo(request.user, kwargs.get("pk"))
            return Response(result, status=status.HTTP_200_OK)
        except (
            GrupoPermissionError,
            GrupoNotFoundError,
            GrupoInUseError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """Listar grupos con validación de permisos"""
        try:
            # Validar permisos antes de listar
            GrupoService.validate_permissions(request.user, "read")
            # Si tiene permisos, usar el método por defecto
            return super().list(request, *args, **kwargs)
        except GrupoPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        """Obtener un grupo específico"""
        try:
            result = GrupoService.get_grupo_by_id(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (GrupoPermissionError, GrupoNotFoundError) as e:
            return Response(e.detail, status=e.status_code)

    # 1. Exportar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_grupo"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, Grupo, tipo_export="excel")

    # 1. Exportar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_grupo"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, Grupo)

    # 2. Campos importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_grupo"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    # 3. Excel con campos para importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_grupo"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    # 4. Importar.
    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["core.add_grupo"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)


class SubgrupoViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = SubgrupoSerializer
    read_serializer_class = SubgrupoReadSerializer
    queryset = Subgrupo.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion"]
    search_date_fields = ["created_at"]
    import_model = ImportarCoreSubgrupo
    service_class = SubgrupoService

    def get_serializer_class(self):
        """Retorna el serializer apropiado según la acción"""
        if self.action in ["list", "retrieve"]:
            return self.read_serializer_class
        return self.serializer_class

    def create(self, request, *args, **kwargs):
        """Crear un nuevo Subgrupo con validaciones personalizadas"""
        try:
            serializer = SubgrupoSerializer(data=request.data)
            result = SubgrupoService.create_subgrupo(request.user, serializer)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            SubgrupoPermissionError,
            SubgrupoRequiredFieldError,
            SubgrupoAlreadyExistsError,
            SubgrupoCreateError,
            SubgrupoValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, *args, **kwargs):
        """Actualizar un Subgrupo existente"""
        try:
            instance = Subgrupo.objects.get(pk=kwargs.get("pk"))
        except Subgrupo.DoesNotExist:
            raise SubgrupoNotFoundError(kwargs.get("pk"))

        try:
            serializer = SubgrupoSerializer(instance, data=request.data, partial=True)
            result = SubgrupoService.update_subgrupo(
                request.user, kwargs.get("pk"), serializer
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            SubgrupoPermissionError,
            SubgrupoRequiredFieldError,
            SubgrupoAlreadyExistsError,
            SubgrupoUpdateError,
            SubgrupoValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, *args, **kwargs):
        """Eliminar un Subgrupo"""
        try:
            result = SubgrupoService.delete_subgrupo(request.user, kwargs.get("pk"))
            return Response(result, status=status.HTTP_200_OK)
        except (
            SubgrupoPermissionError,
            SubgrupoNotFoundError,
            SubgrupoDeleteError,
            SubgrupoInUseError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """Listar subgrupos con validación de permisos"""
        try:
            # Validar permisos antes de listar
            SubgrupoService.validate_permissions(request.user, "read")
            # Si tiene permisos, usar el método por defecto
            return super().list(request, *args, **kwargs)
        except SubgrupoPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        """Obtener un subgrupo específico"""
        try:
            result = SubgrupoService.get_subgrupo_by_id(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            SubgrupoPermissionError,
            SubgrupoNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_subgrupo"], methods=["GET"])
        ],
    )
    def subgrupos_por_grupo(self, request):
        """Obtener subgrupos por lista de grupos"""
        grupos_id = request.query_params.get("grupos_id", None)

        try:
            # Obtener queryset usando el servicio (con todas las validaciones)
            queryset = SubgrupoService.get_subgrupos_by_grupos(request.user, grupos_id)

            page = self.paginate_queryset(queryset)
            if page is not None:
                serializer = SubgrupoReadSerializer(page, many=True)
                return self.get_paginated_response(serializer.data)

            serializer = SubgrupoReadSerializer(queryset, many=True)
            return Response(serializer.data, status=status.HTTP_200_OK)

        except (
            SubgrupoPermissionError,
            SubgrupoNotFoundError,
            SubgrupoRequiredFieldError,
            SubgrupoValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_subgrupo"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, Subgrupo, tipo_export="excel")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_subgrupo"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, Subgrupo)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_subgrupo"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_subgrupo"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_subgrupo"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)


class GrupoReadViewSet(BaseReadOnlyViewSet):
    serializer_class = GrupoSerializer
    queryset = Grupo.objects.all()

    def get_queryset(self):
        queryset = super().get_queryset()
        clase_documento = parse_clase_documento_param(
            self.request.query_params.get("clase_documento")
        )
        return aplicar_filtro_grupo_usar_en_facturacion_queryset(
            queryset, clase_documento
        )
