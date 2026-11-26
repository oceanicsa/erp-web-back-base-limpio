from django.db.models import Q
from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.errors.errores_ciudad import (
    CiudadCreateError,
    CiudadDeleteError,
    CiudadDuplicateError,
    CiudadInUseError,
    CiudadNotFoundError,
    CiudadPermissionError,
    CiudadRegionNotFoundError,
    CiudadRequiredFieldError,
    CiudadUpdateError,
    CiudadValidationError,
)
from ewoa.common.errors.errores_pais import (
    PaisCreateError,
    PaisDeleteError,
    PaisDuplicateError,
    PaisInUseError,
    PaisNotFoundError,
    PaisPermissionError,
    PaisRequiredFieldError,
    PaisUpdateError,
    PaisValidationError,
)
from ewoa.common.errors.errores_region import (
    RegionCreateError,
    RegionDeleteError,
    RegionDuplicateError,
    RegionInUseError,
    RegionNotFoundError,
    RegionPaisNotFoundError,
    RegionPermissionError,
    RegionRequiredFieldError,
    RegionUpdateError,
    RegionValidationError,
)
from ewoa.common.models.pais import Ciudad, Pais, Region
from ewoa.common.serializers.pais import (
    CiudadDisplaySerializer,
    CiudadReadSerializer,
    CiudadSerializer,
    PaisSerializer,
    RegionReadSerializer,
    RegionSerializer,
)
from ewoa.common.services.ciudad_services import CiudadService
from ewoa.common.services.pais_services import PaisService
from ewoa.common.services.region_services import RegionService
from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.mixins import FormMetadataMixin, SearchableMixin
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet, DeleteMixin
from ewoa.importer.models.core import (
    ImportarCoreCiudad,
    ImportarCorePais,
    ImportarCoreRegion,
)
from ewoa.utils.permissions import get_dynamic_permissions


class PaisViewSet(
    SearchableMixin,
    CustomModelViewSet,
):
    serializer_class = PaisSerializer
    queryset = Pais.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion", "codigo_dane", "codigo_iso"]
    search_date_fields = ["created_at"]
    service_class = PaisService
    import_model = ImportarCorePais

    def create(self, request):
        """Crear nuevo país."""
        try:
            serializer = PaisSerializer(data=request.data)
            result = PaisService.create_pais(request.user, serializer)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            PaisPermissionError,
            PaisRequiredFieldError,
            PaisDuplicateError,
            PaisCreateError,
            PaisValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, pk=None, partial=False):
        """Actualizar país existente."""
        try:
            try:
                instance = Pais.objects.get(pk=pk)
            except Pais.DoesNotExist:
                raise PaisNotFoundError()
            serializer = PaisSerializer(instance, data=request.data, partial=partial)
            result = PaisService.update_pais(request.user, pk, serializer)
            return Response(result, status=status.HTTP_200_OK)
        except (
            PaisPermissionError,
            PaisNotFoundError,
            PaisRequiredFieldError,
            PaisDuplicateError,
            PaisUpdateError,
            PaisValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, pk=None):
        """Eliminar país."""
        try:
            result = PaisService.delete_pais(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            PaisPermissionError,
            PaisNotFoundError,
            PaisInUseError,
            PaisDeleteError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """Listar países con validación de permisos"""
        try:
            # Validar permisos antes de listar
            PaisService.validate_permissions(request.user, "read")
            # Si tiene permisos, usar el método por defecto
            return super().list(request, *args, **kwargs)
        except PaisPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        """Obtener país por ID."""
        try:
            result = PaisService.get_pais_by_id(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            PaisPermissionError,
            PaisNotFoundError,
            PaisValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_pais"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, Pais, order_by="descripcion", tipo_export="excel"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_pais"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, Pais, order_by="descripcion")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_pais"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_pais"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["common.add_pais"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)


class RegionViewSet(
    SearchableMixin,
    CustomModelViewSet,
):
    serializer_class = RegionSerializer
    display_serializer_class = RegionReadSerializer
    queryset = Region.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion", "pais__descripcion"]
    search_date_fields = ["created_at"]
    import_model = ImportarCoreRegion
    service_class = RegionService

    def get_serializer_class(self):
        """Retorna el serializer apropiado según la acción"""
        if self.action in ["list", "retrieve"]:
            return self.display_serializer_class
        return self.serializer_class

    def create(self, request):
        """Crear nueva región."""
        try:
            serializer = RegionSerializer(data=request.data)
            result = RegionService.create_Region(request.user, serializer)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            RegionPermissionError,
            RegionRequiredFieldError,
            RegionDuplicateError,
            RegionCreateError,
            RegionValidationError,
            RegionPaisNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, pk=None, partial=False):
        """Actualizar región existente."""
        try:
            try:
                instance = Region.objects.get(pk=pk)
            except Region.DoesNotExist:
                raise RegionNotFoundError()

            serializer = RegionSerializer(instance, data=request.data, partial=partial)
            result = RegionService.update_Region(request.user, pk, serializer)
            return Response(result, status=status.HTTP_200_OK)
        except (
            RegionPermissionError,
            RegionNotFoundError,
            RegionRequiredFieldError,
            RegionDuplicateError,
            RegionUpdateError,
            RegionValidationError,
            RegionPaisNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, pk=None):
        """Eliminar región."""
        try:
            result = RegionService.delete_Region(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            RegionPermissionError,
            RegionNotFoundError,
            RegionInUseError,
            RegionDeleteError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """Listar regiones con validación de permisos"""
        try:
            # Validar permisos antes de listar
            RegionService.validate_permissions(request.user, "read")
            # Si tiene permisos, usar el método por defecto
            return super().list(request, *args, **kwargs)
        except RegionPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        """Obtener región por ID."""
        try:
            result = RegionService.get_Region_by_id(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            RegionPermissionError,
            RegionNotFoundError,
            RegionValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_region"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, Region, order_by="descripcion", tipo_export="excel"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_region"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, Region, order_by="descripcion")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_region"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_region"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["common.add_region"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_region"], methods=["GET"])
        ],
    )
    def regiones_por_pais(self, request):
        """Obtener regiones por país."""
        RegionService.validate_permissions(request.user, "read")

        if not request.query_params.get("pais_id"):
            raise RegionValidationError(
                errors_dict={
                    "pais_id": [
                        {
                            "code": "REGDEP_001",
                            "message": "El parámetro 'pais_id' es requerido",
                            "solution": "Proporcione un ID válido de país",
                        }
                    ]
                }
            )

        try:
            pais = Pais.objects.get(pk=request.query_params.get("pais_id"))
            regiones = pais.region_set.all()
            return Response(
                RegionSerializer(regiones, many=True).data, status=status.HTTP_200_OK
            )
        except Pais.DoesNotExist:
            raise RegionPaisNotFoundError()


class CiudadViewSet(SearchableMixin, CustomModelViewSet):

    serializer_class = CiudadSerializer
    queryset = Ciudad.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion"]
    search_date_fields = ["created_at"]
    display_serializer_class = CiudadReadSerializer
    service_class = CiudadService
    import_model = ImportarCoreCiudad

    def get_serializer_class(self):
        if self.action in ["list", "retrieve"]:
            return self.display_serializer_class
        return self.serializer_class

    def create(self, request):
        """Crear nueva ciudad."""
        try:
            serializer = CiudadSerializer(data=request.data)
            result = CiudadService.create_ciudad(request.user, serializer)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            CiudadPermissionError,
            CiudadRequiredFieldError,
            CiudadDuplicateError,
            CiudadCreateError,
            CiudadValidationError,
            CiudadRegionNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, pk=None, partial=False):
        """Actualizar ciudad existente."""
        try:
            try:
                instance = Ciudad.objects.get(pk=pk)
            except Ciudad.DoesNotExist:
                raise CiudadNotFoundError()

            serializer = CiudadSerializer(instance, data=request.data, partial=partial)
            result = CiudadService.update_ciudad(request.user, pk, serializer)
            return Response(result, status=status.HTTP_200_OK)
        except (
            CiudadPermissionError,
            CiudadNotFoundError,
            CiudadRequiredFieldError,
            CiudadDuplicateError,
            CiudadUpdateError,
            CiudadValidationError,
            CiudadRegionNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, pk=None):
        """Eliminar ciudad."""
        try:
            result = CiudadService.delete_ciudad(request.user, int(pk))
            return Response(result, status=status.HTTP_200_OK)
        except (
            CiudadPermissionError,
            CiudadNotFoundError,
            CiudadInUseError,
            CiudadDeleteError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """Listar ciudades con validación de permisos"""
        try:
            # Validar permisos antes de listar
            CiudadService.validate_permissions(request.user, "read")
            # Si tiene permisos, usar el método por defecto
            return super().list(request, *args, **kwargs)
        except CiudadPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        """Obtener ciudad por ID."""
        try:
            result = CiudadService.get_ciudad_by_id(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            CiudadPermissionError,
            CiudadNotFoundError,
            CiudadValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_ciudad"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, Ciudad, order_by="descripcion", tipo_export="excel"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_ciudad"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, Ciudad, order_by="descripcion")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_ciudad"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_ciudad"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["common.add_ciudad"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_ciudad"], methods=["GET"])
        ],
    )
    def ciudades_por_region(self, request):
        try:
            RegionService.validate_permissions(request.user, "read")

            if not request.query_params.get("region_id"):
                raise RegionValidationError(
                    errors_dict={
                        "region_id": [
                            {
                                "code": "REGDEP_001",
                                "message": "El parámetro 'region_id' es requerido",
                                "solution": "Proporcione un ID válido de región",
                            }
                        ]
                    }
                )

            region = Region.objects.get(pk=int(request.query_params.get("region_id")))
            ciudades = region.ciudad_set.all()
            return Response(
                CiudadSerializer(ciudades, many=True).data, status=status.HTTP_200_OK
            )
        except Region.DoesNotExist:
            raise RegionNotFoundError()
