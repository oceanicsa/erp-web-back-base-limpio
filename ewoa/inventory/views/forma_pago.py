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
from ewoa.importer.models.inventory import ImportarInventoryFormaDePago
from ewoa.inventory.errors.errores_forma_pago import (
    FormaPagoAlreadyExistsError,
    FormaPagoCreateError,
    FormaPagoDeleteError,
    FormaPagoInUseError,
    FormaPagoNotFoundError,
    FormaPagoPermissionError,
    FormaPagoPlazosError,
    FormaPagoRequiredFieldError,
    FormaPagoUpdateError,
    FormaPagoValidationError,
)
from ewoa.inventory.models.forma_pago import FormaDePago
from ewoa.inventory.serializers.forma_pago import (
    FormaDePagoReadSerializer,
    FormaDePagoSerializer,
    FormaDePagoSerializerDisplaySerializer,
)
from ewoa.inventory.services.forma_pago_services import FormaPagoService
from ewoa.utils.permissions import get_dynamic_permissions


class FormaDePagoViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = FormaDePagoSerializer
    queryset = FormaDePago.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    ordering_fields = ("descripcion", "codigo_externo", "activo", "created_at")
    ordering = ("descripcion", "codigo_externo")
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion", "medio_pago_dian__descripcion"]
    search_date_fields = ["created_at"]
    import_model = ImportarInventoryFormaDePago
    service_class = FormaPagoService
    display_serializer_class = FormaDePagoReadSerializer

    @staticmethod
    def _query_param_truthy(value) -> bool:
        if value is None:
            return False
        return str(value).lower() in ("1", "true", "t", "yes", "y")

    def get_queryset(self):
        qs = super().get_queryset()
        if self.action not in ("search_display_name", "all_display_name", "search"):
            return qs

        params = getattr(self.request, "query_params", {})
        if self._query_param_truthy(params.get("include_inactivos")):
            return qs

        activo_raw = params.get("activo")
        if activo_raw is not None:
            return qs.filter(activo=self._query_param_truthy(activo_raw))

        return qs.filter(activo=True)

    def get_serializer_class(self):
        """Retorna el serializer apropiado según la acción"""
        if self.action in ["list", "retrieve"]:
            return self.display_serializer_class
        return self.serializer_class

    def create(self, request):
        try:
            serializer = FormaDePagoSerializer(data=request.data)
            result = FormaPagoService.create_forma_pago(request.user, serializer)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            FormaPagoPermissionError,
            FormaPagoRequiredFieldError,
            FormaPagoAlreadyExistsError,
            FormaPagoCreateError,
            FormaPagoPlazosError,
            FormaPagoValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, pk=None, partial=False):
        try:
            instance = FormaDePago.objects.get(pk=pk)
        except FormaDePago.DoesNotExist:
            raise FormaPagoNotFoundError()

        try:
            serializer = FormaDePagoSerializer(
                instance, data=request.data, partial=partial
            )
            result = FormaPagoService.update_forma_pago(request.user, pk, serializer)
            return Response(result, status=status.HTTP_200_OK)
        except (
            FormaPagoPermissionError,
            FormaPagoRequiredFieldError,
            FormaPagoAlreadyExistsError,
            FormaPagoUpdateError,
            FormaPagoPlazosError,
            FormaPagoValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, pk=None):
        try:
            result = FormaPagoService.delete_forma_pago(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            FormaPagoPermissionError,
            FormaPagoNotFoundError,
            FormaPagoDeleteError,
            FormaPagoInUseError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """Listar formas de pago con validación de permisos"""
        try:
            # Validar permisos antes de listar
            FormaPagoService.validate_permissions(request.user, "read")
            # Si tiene permisos, usar el método por defecto
            return super().list(request, *args, **kwargs)
        except FormaPagoPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        try:
            result = FormaPagoService.get_forma_pago_by_id(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            FormaPagoPermissionError,
            FormaPagoNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_formadepago"], methods=["GET"])
        ],
    )
    def search(self, request):
        """
        Búsqueda de formas de pago por descripción.
        Utiliza unaccent para ignorar acentos y tildes.
        El SearchableMixin ya aplica el filtro en get_queryset() cuando hay
        un parámetro 'search' en query_params.
        """
        queryset = self.get_queryset()

        # Aplicar paginación si está configurada
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = FormaDePagoSerializerDisplaySerializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = FormaDePagoSerializerDisplaySerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    # 1. Exportar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_formadepago"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, FormaDePago, tipo_export="excel")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_formadepago"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, FormaDePago)

    # 2. Campos importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_formadepago"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    # 3. Excel con campos para importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_formadepago"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    # 4. Importar.
    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["core.add_formadepago"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)
