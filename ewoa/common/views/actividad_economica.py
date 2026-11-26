from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.errors.errores_actividad_economica import (
    ActividadEconomicaAlreadyExistsError,
    ActividadEconomicaCreateError,
    ActividadEconomicaDeleteError,
    ActividadEconomicaInUseError,
    ActividadEconomicaNotFoundError,
    ActividadEconomicaPermissionError,
    ActividadEconomicaRequiredFieldError,
    ActividadEconomicaUpdateError,
    ActividadEconomicaValidationError,
)
from ewoa.common.models.actividad_economica import ActividadEconomica
from ewoa.common.serializers.actividad_economica import ActividadEconomicaSerializer
from ewoa.common.services.actividad_economica_services import ActividadEconomicaService
from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.importer.models.core import ImportarCoreActividadEconomica
from ewoa.utils.permissions import get_dynamic_permissions


class ActividadEconomicaViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = ActividadEconomicaSerializer
    queryset = ActividadEconomica.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    import_model = ImportarCoreActividadEconomica
    search_fields = ["codigo", "descripcion"]
    search_date_fields = ["created_at"]
    service_class = ActividadEconomicaService

    def create(self, request, *args, **kwargs):
        """Crear nueva Actividad Económica con validaciones personalizadas"""
        try:
            serializer = ActividadEconomicaSerializer(data=request.data)
            result = ActividadEconomicaService.create_actividad_economica(
                request.user, serializer
            )
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            ActividadEconomicaPermissionError,
            ActividadEconomicaRequiredFieldError,
            ActividadEconomicaAlreadyExistsError,
            ActividadEconomicaCreateError,
            ActividadEconomicaValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, *args, **kwargs):
        """Modificar Actividad Económica existente con validaciones personalizadas"""
        try:
            actividad_economica_id = kwargs.get("pk")
            instancia = ActividadEconomica.objects.get(pk=actividad_economica_id)

            data = request.data.copy()
            data["id"] = actividad_economica_id
            serializer = ActividadEconomicaSerializer(instancia, data=data)
            result = ActividadEconomicaService.update_actividad_economica(
                request.user, serializer
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            ActividadEconomicaPermissionError,
            ActividadEconomicaRequiredFieldError,
            ActividadEconomicaAlreadyExistsError,
            ActividadEconomicaUpdateError,
            ActividadEconomicaNotFoundError,
            ActividadEconomicaValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """Listar actividades económicas con validación de permisos"""
        try:
            # Validar permisos antes de listar
            ActividadEconomicaService.validate_permissions(request.user, "read")
            # Si tiene permisos, usar el método por defecto
            return super().list(request, *args, **kwargs)
        except ActividadEconomicaPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, *args, **kwargs):
        """Obtener Actividad Económica por ID con validaciones personalizadas"""
        try:
            actividad_economica_id = kwargs.get("pk")
            result = ActividadEconomicaService.get_actividad_economica_by_id(
                request.user, actividad_economica_id
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            ActividadEconomicaPermissionError,
            ActividadEconomicaNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, *args, **kwargs):
        """Eliminar Actividad Económica con validaciones personalizadas"""
        try:
            actividad_economica_id = kwargs.get("pk")
            result = ActividadEconomicaService.delete_actividad_economica(
                request.user, actividad_economica_id
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            ActividadEconomicaPermissionError,
            ActividadEconomicaNotFoundError,
            ActividadEconomicaInUseError,
            ActividadEconomicaDeleteError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_actividadeconomica"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, ActividadEconomica, tipo_export="excel")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_actividadeconomica"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, ActividadEconomica)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_actividadeconomica"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_actividadeconomica"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["common.add_actividadeconomica"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)
