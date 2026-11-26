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
from ewoa.nomina.models import ContratoEmpleado
from ewoa.nomina.serializers.contrato import (
    ContratoEmpleadoDisplaySerializer,
    ContratoEmpleadoSerializer,
    RetirarContratoSerializer,
)
from ewoa.nomina.services.contrato_empleado_service import ContratoEmpleadoService
from ewoa.utils.permissions import get_dynamic_permissions


class ContratoEmpleadoViewSet(
    FormMetadataMixin,
    DynamicFormViewMixin,
    SearchableMixin,
    CustomModelViewSet,
):
    serializer_class = ContratoEmpleadoSerializer
    display_serializer_class = ContratoEmpleadoDisplaySerializer
    queryset = ContratoEmpleado.objects.select_related(
        "empleado",
        "tipo_nomina",
        "tipo_contrato",
        "tipo_cotizante",
        "sub_tipo_cotizante",
        "centro_costo",
        "ciudad_laboral",
        "banco",
        "medio_pago",
        "forma_pago",
        "entidad_eps",
        "entidad_afp",
        "entidad_cesantia",
        "entidad_ccf",
        "entidad_arl",
        "riesgo_arl",
        "cargo",
        "retiro_motivo",
    ).all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = [
        "numero_contrato",
        "empleado__identificacion",
        "empleado__nombre_completo",
    ]
    filterset_fields = ["empleado", "estado_contrato", "tipo_nomina", "tipo_contrato"]
    service_class = ContratoEmpleadoService

    def get_permissions(self):
        perms = super().get_permissions()
        if self.request.method not in ("GET", "HEAD", "OPTIONS"):
            return [PlanActivoPermission(), RequireModuloNominaPermission(), *perms]
        return perms

    def get_display_serializer_class(self):
        return ContratoEmpleadoDisplaySerializer

    def get_display_serializer(self, model_class):
        if model_class is ContratoEmpleado:
            return ContratoEmpleadoDisplaySerializer
        return create_display_serializer(model_class)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        instance = ContratoEmpleadoService.crear(
            request.user, serializer.validated_data
        )
        out = self.get_serializer(instance)
        return Response(out.data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        partial = kwargs.get("partial", False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        contrato = ContratoEmpleadoService.actualizar(
            request.user,
            instance.pk,
            serializer.validated_data,
            partial=partial,
        )
        return Response(self.get_serializer(contrato).data)

    def destroy(self, request, *args, **kwargs):
        ContratoEmpleadoService.eliminar(request.user, int(kwargs["pk"]))
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["nomina.view_contratoempleado"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request,
            ContratoEmpleado,
            tipo_export="excel",
            order_by="fecha_ingreso",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["nomina.view_contratoempleado"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(
            request, ContratoEmpleado, order_by="fecha_ingreso"
        )

    @action(
        detail=True,
        methods=["get"],
        url_path="listo",
        permission_classes=[
            get_dynamic_permissions(["nomina.view_contratoempleado"], methods=["GET"])
        ],
    )
    def listo(self, request, pk=None):
        contrato = self.get_object()
        return Response(ContratoEmpleadoService.obtener_estado_listo(contrato))

    @action(
        detail=True,
        methods=["post"],
        url_path="retirar",
        permission_classes=[
            get_dynamic_permissions(
                ["nomina.change_contratoempleado"], methods=["POST"]
            )
        ],
    )
    def retirar(self, request, pk=None):
        serializer = RetirarContratoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        contrato = ContratoEmpleadoService.retirar(
            request.user, int(pk), serializer.validated_data
        )
        return Response(self.get_serializer(contrato).data)

    def handle_exception(self, exc):
        if isinstance(exc, NominaError):
            return Response(exc.detail, status=exc.status_code)
        return super().handle_exception(exc)
