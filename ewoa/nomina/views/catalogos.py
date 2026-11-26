"""ViewSets de catálogos de nómina (lectura; retiro-motivos es CRUD tenant)."""

from datetime import date

from django.utils.translation import gettext as _
from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import BasePermission, DjangoModelPermissions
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
from ewoa.core.utils.viewsets import CustomModelReadViewSet, CustomModelViewSet
from ewoa.nomina.errors.errores_nomina import NominaError, NominaValidationError
from ewoa.nomina.models import (
    Cargo,
    DiaFestivo,
    EntidadNomina,
    NominaConcepto,
    NominaEmpresaConfig,
    RetiroMotivo,
    RiesgoArl,
    SubTipoCotizante,
    TablaRangoLey,
    TipoContrato,
    TipoCotizante,
    TipoNomina,
    ValorLey,
)
from ewoa.nomina.serializers.catalogos import (
    CargoDisplaySerializer,
    CargoSerializer,
    DiaFestivoDisplaySerializer,
    DiaFestivoSerializer,
    EntidadNominaDisplaySerializer,
    EntidadNominaSerializer,
    NominaConceptoDisplaySerializer,
    NominaConceptoSerializer,
    NominaEmpresaConfigSerializer,
    RetiroMotivoDisplaySerializer,
    RetiroMotivoSerializer,
    RiesgoArlDisplaySerializer,
    RiesgoArlSerializer,
    SubTipoCotizanteDisplaySerializer,
    SubTipoCotizanteSerializer,
    TablaRangoLeyDisplaySerializer,
    TablaRangoLeySerializer,
    TipoContratoDisplaySerializer,
    TipoContratoSerializer,
    TipoCotizanteDisplaySerializer,
    TipoCotizanteSerializer,
    TipoNominaDisplaySerializer,
    TipoNominaSerializer,
    ValorLeyDisplaySerializer,
    ValorLeySerializer,
)
from ewoa.nomina.services.concepto_service import ConceptoService
from ewoa.nomina.services.config_service import NominaConfigService
from ewoa.nomina.services.motor.selector import ValorLeySelector
from ewoa.nomina.services.retiro_motivo_service import RetiroMotivoService
from ewoa.utils.permissions import get_dynamic_permissions


class NominaDisplayMixin:
    _DISPLAY_SERIALIZERS_BY_MODEL = {
        "TipoNomina": TipoNominaDisplaySerializer,
        "TipoContrato": TipoContratoDisplaySerializer,
        "TipoCotizante": TipoCotizanteDisplaySerializer,
        "SubTipoCotizante": SubTipoCotizanteDisplaySerializer,
        "EntidadNomina": EntidadNominaDisplaySerializer,
        "RiesgoArl": RiesgoArlDisplaySerializer,
        "RetiroMotivo": RetiroMotivoDisplaySerializer,
        "Cargo": CargoDisplaySerializer,
        "ValorLey": ValorLeyDisplaySerializer,
        "DiaFestivo": DiaFestivoDisplaySerializer,
        "TablaRangoLey": TablaRangoLeyDisplaySerializer,
        "NominaConcepto": NominaConceptoDisplaySerializer,
    }

    def get_display_serializer_class(self):
        model_name = self.queryset.model.__name__
        serializer = self._DISPLAY_SERIALIZERS_BY_MODEL.get(model_name)
        if serializer:
            return serializer
        return create_display_serializer(self.queryset.model)

    def get_display_serializer(self, model_class):
        serializer = self._DISPLAY_SERIALIZERS_BY_MODEL.get(model_class.__name__)
        if serializer:
            return serializer
        return create_display_serializer(model_class)


class NominaCatalogReadViewSet(
    NominaDisplayMixin,
    FormMetadataMixin,
    DynamicFormViewMixin,
    SearchableMixin,
    CustomModelReadViewSet,
):
    permission_classes = [DjangoModelPermissions]
    http_method_names = ["get", "head", "options"]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if "ordering" in cls.__dict__:
            return
        queryset = getattr(cls, "queryset", None)
        model = getattr(queryset, "model", None)
        if model is None:
            return
        meta_ordering = tuple(model._meta.ordering or ())
        if meta_ordering:
            cls.ordering = meta_ordering


class TipoNominaViewSet(NominaCatalogReadViewSet):
    serializer_class = TipoNominaSerializer
    queryset = TipoNomina.objects.all()
    search_fields = ["descripcion"]
    filterset_fields = ["activo"]


class TipoContratoViewSet(NominaCatalogReadViewSet):
    serializer_class = TipoContratoSerializer
    queryset = TipoContrato.objects.all()
    search_fields = ["descripcion"]
    filterset_fields = ["activo", "tipo_duracion"]


class TipoCotizanteViewSet(NominaCatalogReadViewSet):
    serializer_class = TipoCotizanteSerializer
    queryset = TipoCotizante.objects.all()
    search_fields = ["codigo", "descripcion"]
    filterset_fields = ["activo", "codigo"]


class SubTipoCotizanteViewSet(NominaCatalogReadViewSet):
    serializer_class = SubTipoCotizanteSerializer
    queryset = SubTipoCotizante.objects.all()
    search_fields = ["codigo", "descripcion"]
    filterset_fields = ["activo", "codigo"]


class EntidadNominaViewSet(NominaCatalogReadViewSet):
    serializer_class = EntidadNominaSerializer
    queryset = EntidadNomina.objects.all()
    search_fields = ["descripcion", "codigo_pila", "nit"]
    filterset_fields = [
        "activo",
        "es_eps",
        "es_afp",
        "es_cesantias",
        "es_arl",
        "es_ccf",
    ]


class RiesgoArlViewSet(NominaCatalogReadViewSet):
    serializer_class = RiesgoArlSerializer
    queryset = RiesgoArl.objects.all()
    search_fields = ["codigo", "descripcion"]
    filterset_fields = ["activo", "codigo"]


class CargoViewSet(NominaCatalogReadViewSet):
    serializer_class = CargoSerializer
    queryset = Cargo.objects.all()
    search_fields = ["descripcion"]
    filterset_fields = ["activo"]


def _fecha_vigencia(request) -> date:
    valor = request.query_params.get("fecha")
    if valor in (None, ""):
        raise NominaValidationError(
            _("La fecha no es válida"), field="fecha"
        )
    try:
        return date.fromisoformat(str(valor))
    except ValueError as exc:
        raise NominaValidationError(
            _("La fecha no es válida"), field="fecha"
        ) from exc


class PuedeConsultarValorVigente(BasePermission):
    """Quien arma un contrato necesita el SMLV aunque no administre la tabla."""

    def has_permission(self, request, view):
        del view
        user = request.user
        if not user.is_authenticated:
            return False
        return any(
            user.has_perm(permiso)
            for permiso in (
                "nomina.view_valorley",
                "nomina.add_contratoempleado",
                "nomina.change_contratoempleado",
            )
        )


class ValorLeyViewSet(NominaCatalogReadViewSet):
    serializer_class = ValorLeySerializer
    queryset = ValorLey.objects.all()
    search_fields = ["codigo", "observaciones"]
    filterset_fields = ["codigo", "fecha", "activo"]

    @action(
        detail=False,
        methods=["get"],
        url_path="vigente",
        permission_classes=[PuedeConsultarValorVigente],
    )
    def vigente(self, request):
        codigo = (request.query_params.get("codigo") or "").strip()
        if codigo not in ValorLey.Codigo.values:
            raise NominaValidationError(
                _("El código no es válido"), field="codigo"
            )
        fecha = _fecha_vigencia(request)
        fila = ValorLeySelector.fila_vigente(codigo, fecha)
        return Response(
            {
                "codigo": fila.codigo,
                "fecha": fila.fecha.isoformat(),
                "valor": fila.valor,
            }
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["nomina.view_valorley"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, ValorLey, tipo_export="excel", order_by="fecha"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["nomina.view_valorley"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, ValorLey, order_by="fecha")


class DiaFestivoViewSet(NominaCatalogReadViewSet):
    serializer_class = DiaFestivoSerializer
    queryset = DiaFestivo.objects.all()
    search_fields = ["descripcion"]
    filterset_fields = ["fecha", "activo"]


class TablaRangoLeyViewSet(NominaCatalogReadViewSet):
    serializer_class = TablaRangoLeySerializer
    queryset = TablaRangoLey.objects.all()
    search_fields = ["codigo"]
    filterset_fields = ["codigo", "fecha", "activo"]


class NominaConceptoViewSet(
    NominaDisplayMixin,
    FormMetadataMixin,
    DynamicFormViewMixin,
    SearchableMixin,
    CustomModelViewSet,
):
    serializer_class = NominaConceptoSerializer
    queryset = NominaConcepto.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["codigo", "nombre"]
    filterset_fields = ["tipo", "clase", "activo", "es_sistema"]
    service_class = ConceptoService

    def get_permissions(self):
        perms = super().get_permissions()
        if self.request.method not in ("GET", "HEAD", "OPTIONS"):
            return [PlanActivoPermission(), RequireModuloNominaPermission(), *perms]
        return perms

    def get_queryset(self):
        qs = super().get_queryset()
        clase = self.request.query_params.get("clase")
        if clase:
            return qs.filter(clase=clase)
        return qs.filter(clase=NominaConcepto.Clase.EMPLEADO)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        instance = ConceptoService.crear(request.user, serializer.validated_data)
        return Response(
            self.get_serializer(instance).data, status=status.HTTP_201_CREATED
        )

    def update(self, request, *args, **kwargs):
        partial = kwargs.get("partial", False)
        serializer = self.get_serializer(
            self.get_object(), data=request.data, partial=partial
        )
        serializer.is_valid(raise_exception=True)
        instance = ConceptoService.actualizar(
            request.user, int(kwargs["pk"]), serializer.validated_data
        )
        return Response(self.get_serializer(instance).data)

    def destroy(self, request, *args, **kwargs):
        ConceptoService.eliminar(request.user, int(kwargs["pk"]))
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["nomina.view_nominaconcepto"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, NominaConcepto, tipo_export="excel", order_by="codigo"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["nomina.view_nominaconcepto"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, NominaConcepto, order_by="codigo")

    def handle_exception(self, exc):
        if isinstance(exc, NominaError):
            return Response(exc.detail, status=exc.status_code)
        return super().handle_exception(exc)


class NominaEmpresaConfigViewSet(
    NominaDisplayMixin,
    FormMetadataMixin,
    DynamicFormViewMixin,
    CustomModelViewSet,
):
    serializer_class = NominaEmpresaConfigSerializer
    queryset = NominaEmpresaConfig.objects.all()
    permission_classes = [
        PlanActivoPermission,
        RequireModuloNominaPermission,
        DjangoModelPermissions,
    ]
    http_method_names = ["get", "patch", "head", "options"]

    def list(self, request, *args, **kwargs):
        config = NominaConfigService.obtener(request.user)
        return Response(self.get_serializer(config).data)

    def retrieve(self, request, *args, **kwargs):
        return self.list(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        config = NominaConfigService.actualizar(request.user, serializer.validated_data)
        return Response(self.get_serializer(config).data)

    def handle_exception(self, exc):
        if isinstance(exc, NominaError):
            return Response(exc.detail, status=exc.status_code)
        return super().handle_exception(exc)


class RetiroMotivoViewSet(
    NominaDisplayMixin,
    FormMetadataMixin,
    DynamicFormViewMixin,
    SearchableMixin,
    CustomModelViewSet,
):
    serializer_class = RetiroMotivoSerializer
    queryset = RetiroMotivo.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion"]
    filterset_fields = ["activo"]
    service_class = RetiroMotivoService

    def get_permissions(self):
        perms = super().get_permissions()
        if self.request.method not in ("GET", "HEAD", "OPTIONS"):
            return [PlanActivoPermission(), RequireModuloNominaPermission(), *perms]
        return perms

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        instance = RetiroMotivoService.crear(request.user, serializer.validated_data)
        out = self.get_serializer(instance)
        return Response(out.data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        partial = kwargs.get("partial", False)
        serializer = self.get_serializer(
            self.get_object(), data=request.data, partial=partial
        )
        serializer.is_valid(raise_exception=True)
        instance = RetiroMotivoService.actualizar(
            request.user, int(kwargs["pk"]), serializer.validated_data
        )
        return Response(self.get_serializer(instance).data)

    def destroy(self, request, *args, **kwargs):
        RetiroMotivoService.eliminar(request.user, int(kwargs["pk"]))
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["nomina.view_retiromotivo"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, RetiroMotivo, tipo_export="excel", order_by="descripcion"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["nomina.view_retiromotivo"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, RetiroMotivo, order_by="descripcion")

    def handle_exception(self, exc):
        if isinstance(exc, NominaError):
            return Response(exc.detail, status=exc.status_code)
        return super().handle_exception(exc)
