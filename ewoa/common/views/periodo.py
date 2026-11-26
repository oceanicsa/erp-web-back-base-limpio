from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.errors.errores_periodo import (
    PeriodoAlreadyClosedError,
    PeriodoAlreadyExistsError,
    PeriodoAlreadyOpenError,
    PeriodoCreateError,
    PeriodoHasExistingError,
    PeriodoNotFoundError,
    PeriodoPermissionError,
    PeriodoRequiredFieldError,
    PeriodoUpdateError,
)
from ewoa.common.models.periodo import Periodo
from ewoa.common.serializers.periodo import PeriodoSerializer
from ewoa.common.services.periodo_services import PeriodoService
from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.importer.models.core import ImportarCorePeriodo
from ewoa.utils.permissions import get_dynamic_permissions


class PeriodoViewSet(SearchableMixin, CustomModelViewSet):
    """Viewset para el modelo Periodo."""

    serializer_class = PeriodoSerializer
    queryset = Periodo.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    filterset_fields = ["anio", "mes", "estado"]
    pagination_class = CustomPageNumberPagination
    search_fields = ["anio", "mes", "descripcion"]
    search_date_fields = ["created_at"]
    import_model = ImportarCorePeriodo
    service_class = PeriodoService

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_periodo"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, Periodo, order_by="anio", tipo_export="excel"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_periodo"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, Periodo, order_by="anio")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_periodo"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_periodo"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["common.add_periodo"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)

    @action(
        detail=False,
        methods=["post"],
        url_path="abrir",
        permission_classes=[
            get_dynamic_permissions(["common.add_periodo"], methods=["POST"])
        ],
    )
    def abrir(self, request):
        """
        Abrir un nuevo período
        """
        try:
            result = PeriodoService.abrir_periodo(request.user, request.data)

            return Response(result, status=status.HTTP_201_CREATED)

        except (
            PeriodoCreateError,
            PeriodoRequiredFieldError,
            PeriodoAlreadyExistsError,
            PeriodoHasExistingError,
            PeriodoPermissionError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["put"],
        url_path="cerrar",
        permission_classes=[
            get_dynamic_permissions(["common.change_periodo"], methods=["PUT"])
        ],
    )
    def cerrar(self, request, pk=None):
        """
        Cerrar un período
        """
        try:
            result = PeriodoService.cerrar_periodo(request.user, pk, request.data)

            return Response(result, status=status.HTTP_200_OK)

        except (
            PeriodoUpdateError,
            PeriodoNotFoundError,
            PeriodoAlreadyClosedError,
            PeriodoPermissionError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["put"],
        url_path="reaperturar",
        permission_classes=[
            get_dynamic_permissions(["common.change_periodo"], methods=["PUT"])
        ],
    )
    def reaperturar(self, request, pk=None):
        """
        Reaperturar un período
        """
        try:
            result = PeriodoService.reaperturar_periodo(request.user, pk, request.data)

            return Response(result, status=status.HTTP_200_OK)

        except (
            PeriodoUpdateError,
            PeriodoNotFoundError,
            PeriodoAlreadyOpenError,
            PeriodoPermissionError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """Listar períodos con validación de permisos"""
        try:
            # Validar permisos antes de listar
            PeriodoService.validate_permissions(request.user, "read")
            # Si tiene permisos, usar el método por defecto
            return super().list(request, *args, **kwargs)
        except PeriodoPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        """
        Obtener un período por ID
        """
        try:
            result = PeriodoService.get_periodo_by_id(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)

        except (PeriodoNotFoundError, PeriodoPermissionError) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_periodo"], methods=["GET"])
        ],
    )
    def periodos_anteriores(self, request, pk=None):
        """
        Obtener si tiene períodos anteriores
        """
        try:
            result = PeriodoService.get_periodos_anteriores_by_id(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (PeriodoPermissionError, PeriodoNotFoundError) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["common.change_periodo"], methods=["POST"])
        ],
    )
    def crear_periodo_especifico(self, request):
        """
        Crear un período específico
        """
        try:
            data = request.data
            anio = data.get("anio")
            mes = data.get("mes")
            if anio is None or mes is None:
                raise PeriodoRequiredFieldError()
            PeriodoService.crear_periodo_especifico(request.user, anio, mes)
            return Response(
                {"message": "Período creado exitosamente"}, status=status.HTTP_200_OK
            )
        except (
            PeriodoPermissionError,
            PeriodoRequiredFieldError,
            PeriodoAlreadyExistsError,
        ) as e:
            return Response(e.detail, status=e.status_code)
