from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.DynamicMixins import DynamicFormViewMixin
from ewoa.core.models.mixins import FormMetadataMixin, SearchableMixin
from ewoa.core.permissions.plan_permissions import (
    PlanActivoPermission,
    RequireModuloNominaPermission,
)
from ewoa.core.utils.dynamic_serializers import create_display_serializer
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.nomina.errors.errores_nomina import NominaError
from ewoa.nomina.models import Empleado
from ewoa.nomina.serializers.empleado import (
    EmpleadoDisplaySerializer,
    EmpleadoSerializer,
)
from ewoa.nomina.services.empleado_service import EmpleadoService
from ewoa.utils.permissions import get_dynamic_permissions


class EmpleadoViewSet(
    FormMetadataMixin,
    DynamicFormViewMixin,
    SearchableMixin,
    CustomModelViewSet,
):
    serializer_class = EmpleadoSerializer
    display_serializer_class = EmpleadoDisplaySerializer
    queryset = Empleado.objects.select_related(
        "tipo_identificacion",
        "ciudad_residencia",
        "ciudad_nacimiento",
        "ciudad_expedicion_documento",
        "tercero",
    ).all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = [
        "identificacion",
        "nombre_completo",
        "nombre1",
        "apellido1",
        "email",
    ]
    filterset_fields = ["identificacion", "tipo_identificacion", "sexo"]
    service_class = EmpleadoService

    def get_permissions(self):
        perms = super().get_permissions()
        if self.request.method not in ("GET", "HEAD", "OPTIONS"):
            return [PlanActivoPermission(), RequireModuloNominaPermission(), *perms]
        return perms

    def get_display_serializer_class(self):
        return EmpleadoDisplaySerializer

    def get_display_serializer(self, model_class):
        if model_class is Empleado:
            return EmpleadoDisplaySerializer
        return create_display_serializer(model_class)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        instance = EmpleadoService.crear(request.user, serializer.validated_data)
        out = self.get_serializer(instance)
        return Response(out.data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        partial = kwargs.get("partial", False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        empleado = EmpleadoService.actualizar(
            request.user,
            instance.pk,
            serializer.validated_data,
            partial=partial,
        )
        return Response(self.get_serializer(empleado).data)

    def destroy(self, request, *args, **kwargs):
        EmpleadoService.eliminar(request.user, int(kwargs["pk"]))
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["nomina.view_empleado"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, Empleado, tipo_export="excel", order_by="apellido1"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["nomina.view_empleado"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, Empleado, order_by="apellido1")

    def handle_exception(self, exc):
        if isinstance(exc, NominaError):
            return Response(exc.detail, status=exc.status_code)
        return super().handle_exception(exc)
