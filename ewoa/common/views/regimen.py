"""API views for the core app."""

from django.db.models import Q
from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.errors.errores_regimen_fiscal import (
    RegimenFiscalAlreadyExistsError,
    RegimenFiscalCreateError,
    RegimenFiscalDeleteError,
    RegimenFiscalInUseError,
    RegimenFiscalNotFoundError,
    RegimenFiscalPermissionError,
    RegimenFiscalRequiredFieldError,
    RegimenFiscalUpdateError,
    RegimenFiscalValidationError,
)
from ewoa.common.models.regimen import Regimen
from ewoa.common.serializers.regimen import RegimenSerializer
from ewoa.common.services.regimen_fiscal_services import RegimenFiscalService
from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.importer.models.core import ImportarCoreRegimen
from ewoa.utils.permissions import get_dynamic_permissions


class RegimenViewSet(
    SearchableMixin,
    CustomModelViewSet,
):
    serializer_class = RegimenSerializer
    queryset = Regimen.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    import_model = ImportarCoreRegimen
    search_fields = ["descripcion"]
    search_date_fields = ["created_at"]
    service_class = RegimenFiscalService

    def create(self, request, *args, **kwargs):
        """Crear un nuevo Régimen Fiscal con validaciones personalizadas"""
        try:
            serializer = RegimenSerializer(data=request.data)
            result = RegimenFiscalService.create_regimen_fiscal(
                request.user, serializer
            )
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            RegimenFiscalPermissionError,
            RegimenFiscalRequiredFieldError,
            RegimenFiscalAlreadyExistsError,
            RegimenFiscalCreateError,
            RegimenFiscalValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, *args, **kwargs):
        """Modificar Régimen Fiscal existente con validaciones personalizadas"""
        try:
            regimen_fiscal_id = kwargs.get("pk")
            # Obtener la instancia existente
            try:
                instance = Regimen.objects.get(pk=regimen_fiscal_id)
            except Regimen.DoesNotExist:
                raise RegimenFiscalNotFoundError()

            data = request.data.copy()
            data["id"] = regimen_fiscal_id
            # Pasar la instancia al serializer para actualizar, no crear
            serializer = RegimenSerializer(
                instance, data=data, partial=kwargs.get("partial", False)
            )
            result = RegimenFiscalService.update_regimen_fiscal(
                request.user, serializer
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            RegimenFiscalPermissionError,
            RegimenFiscalRequiredFieldError,
            RegimenFiscalAlreadyExistsError,
            RegimenFiscalUpdateError,
            RegimenFiscalNotFoundError,
            RegimenFiscalValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """Listar regímenes fiscales con validación de permisos"""
        try:
            # Validar permisos antes de listar
            RegimenFiscalService.validate_permissions(request.user, "read")
            # Si tiene permisos, usar el método por defecto
            return super().list(request, *args, **kwargs)
        except RegimenFiscalPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, *args, **kwargs):
        """Obtener Régimen Fiscal por ID con validaciones personalizadas"""
        try:
            regimen_fiscal_id = kwargs.get("pk")
            result = RegimenFiscalService.get_regimen_fiscal_by_id(
                request.user, regimen_fiscal_id
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            RegimenFiscalPermissionError,
            RegimenFiscalNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, *args, **kwargs):
        """Eliminar Régimen Fiscal con validaciones personalizadas"""
        try:
            regimen_fiscal_id = kwargs.get("pk")
            result = RegimenFiscalService.delete_regimen_fiscal(
                request.user, regimen_fiscal_id
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            RegimenFiscalPermissionError,
            RegimenFiscalNotFoundError,
            RegimenFiscalInUseError,
            RegimenFiscalDeleteError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_regimen"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, Regimen, tipo_export="excel")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_regimen"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, Regimen)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_regimen"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_regimen"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["common.add_regimen"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)
