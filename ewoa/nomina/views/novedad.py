"""CRUD de novedades de nómina (HE, bonos, deducciones)."""

from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.DynamicMixins import DynamicFormViewMixin
from ewoa.core.models.mixins import FormMetadataMixin, SearchableMixin
from ewoa.core.permissions.plan_permissions import (
    PlanActivoPermission,
    RequireModuloNominaPermission,
)
from ewoa.core.utils.exporter_excel_pdf import exportar_queryset_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.nomina.errors.errores_nomina import NominaError, NominaValidationError
from ewoa.nomina.filters.novedad import NominaNovedadFilter
from ewoa.nomina.models import NominaNovedad
from ewoa.nomina.serializers.novedad import NominaNovedadSerializer
from ewoa.nomina.services.novedad_service import NovedadService
from ewoa.nomina.views.catalogos import NominaDisplayMixin
from ewoa.utils.permissions import get_dynamic_permissions


class NominaNovedadViewSet(
    NominaDisplayMixin,
    FormMetadataMixin,
    DynamicFormViewMixin,
    SearchableMixin,
    CustomModelViewSet,
):
    serializer_class = NominaNovedadSerializer
    queryset = NominaNovedad.objects.select_related(
        "empleado", "concepto"
    ).all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_date_fields = [
        "fecha_inicio",
        "fecha_fin",
        "created_at",
        "updated_at",
    ]
    search_fields = [
        "empleado__identificacion",
        "empleado__nombre1",
        "empleado__apellido1",
        "concepto__codigo",
        "concepto__nombre",
        "observacion",
    ]
    filterset_class = NominaNovedadFilter
    service_class = NovedadService

    def get_permissions(self):
        perms = super().get_permissions()
        if self.request.method not in ("GET", "HEAD", "OPTIONS"):
            return [PlanActivoPermission(), RequireModuloNominaPermission(), *perms]
        return perms

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        instance = NovedadService.crear(request.user, serializer.validated_data)
        return Response(
            self.get_serializer(instance).data, status=status.HTTP_201_CREATED
        )

    def update(self, request, *args, **kwargs):
        partial = kwargs.get("partial", False)
        serializer = self.get_serializer(
            self.get_object(), data=request.data, partial=partial
        )
        serializer.is_valid(raise_exception=True)
        instance = NovedadService.actualizar(
            request.user, int(kwargs["pk"]), serializer.validated_data
        )
        return Response(self.get_serializer(instance).data)

    def destroy(self, request, *args, **kwargs):
        NovedadService.eliminar(request.user, int(kwargs["pk"]))
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["nomina.view_nominanovedad"], methods=["GET"])
        ],
    )
    def _queryset_exportar(self):
        return self.filter_queryset(self.get_queryset()).order_by(
            "-fecha_fin", "-id"
        )

    def exportar(self, request):
        return exportar_queryset_desde_request(
            request,
            self._queryset_exportar(),
            NominaNovedad,
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["nomina.view_nominanovedad"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_queryset_desde_request(
            request,
            self._queryset_exportar(),
            NominaNovedad,
            tipo_export="pdf",
        )

    @action(
        detail=False,
        methods=["get"],
        url_path="plantilla",
        permission_classes=[
            get_dynamic_permissions(["nomina.view_nominanovedad"], methods=["GET"])
        ],
    )
    def plantilla(self, request):
        NovedadService.validar_permisos(request.user, "read")
        return NovedadService.plantilla_importacion_http()

    @action(
        detail=False,
        methods=["post"],
        url_path="importar",
        parser_classes=[MultiPartParser, FormParser],
    )
    def importar(self, request):
        archivo = request.FILES.get("file")
        if archivo is None:
            raise NominaValidationError(
                "Debe enviar un archivo Excel en el campo file",
                field="file",
            )
        if not archivo.name.lower().endswith(".xlsx"):
            raise NominaValidationError("Solo se admite .xlsx", field="file")
        try:
            resultado = NovedadService.importar_desde_archivo(
                request.user, archivo
            )
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(resultado, status=status.HTTP_200_OK)

    def handle_exception(self, exc):
        if isinstance(exc, NominaError):
            return Response(exc.detail, status=exc.status_code)
        return super().handle_exception(exc)
