"""
API views for the inventory app.
"""

import inspect

from django.db import models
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
from ewoa.importer.models.core import (
    ImportarCoreIbuaImpuesto,
    ImportarCoreIbuaTarifa,
    ImportarCoreIcuiTarifa,
    ImportarCoreTarifaInc,
    ImportarCoreTarifaIva,
)
from ewoa.inventory.errors.errores_ibua import (
    IbuaCreateError,
    IbuaDeleteError,
    IbuaDuplicateError,
    IbuaInUseError,
    IbuaNotFoundError,
    IbuaPermissionError,
    IbuaRequiredFieldError,
    IbuaUpdateError,
    IbuaValidationError,
)
from ewoa.inventory.errors.errores_ibua_cabecera import (
    IbuaCabeceraCreateError,
    IbuaCabeceraDeleteError,
    IbuaCabeceraDuplicateError,
    IbuaCabeceraInUseError,
    IbuaCabeceraNotFoundError,
    IbuaCabeceraPermissionError,
    IbuaCabeceraRequiredFieldError,
    IbuaCabeceraUpdateError,
    IbuaCabeceraValidationError,
)
from ewoa.inventory.errors.errores_icui_detalle import (
    IcuiCreateError,
    IcuiDeleteError,
    IcuiDuplicateError,
    IcuiInUseError,
    IcuiNotFoundError,
    IcuiPermissionError,
    IcuiRequiredFieldError,
    IcuiUpdateError,
    IcuiValidationError,
)
from ewoa.inventory.errors.errores_tarifa_impuesto_cigarrillo import (
    TarifaImpuestoCigarrilloCreateError,
    TarifaImpuestoCigarrilloDeleteError,
    TarifaImpuestoCigarrilloDuplicateError,
    TarifaImpuestoCigarrilloInvalidDataError,
    TarifaImpuestoCigarrilloNotFoundError,
    TarifaImpuestoCigarrilloPermissionError,
    TarifaImpuestoCigarrilloRequiredFieldError,
    TarifaImpuestoCigarrilloUpdateError,
    TarifaImpuestoCigarrilloValidationError,
)
from ewoa.inventory.errors.errores_tarifa_inc import (
    TarifaIncCreateError,
    TarifaIncDeleteError,
    TarifaIncDuplicateError,
    TarifaIncInUseError,
    TarifaIncNotFoundError,
    TarifaIncPermissionError,
    TarifaIncRequiredFieldError,
    TarifaIncUpdateError,
    TarifaIncValidationError,
)
from ewoa.inventory.errors.errores_tarifa_iva import (
    TasaImpuestoCreateError,
    TasaImpuestoDeleteError,
    TasaImpuestoDuplicateError,
    TasaImpuestoInUseError,
    TasaImpuestoNotFoundError,
    TasaImpuestoPermissionError,
    TasaImpuestoRequiredFieldError,
    TasaImpuestoUpdateError,
    TasaImpuestoValidationError,
)
from ewoa.inventory.errors.errores_tipo_impuesto_licor import (
    TipoImpuestoLicorCreateError,
    TipoImpuestoLicorDeleteError,
    TipoImpuestoLicorDuplicateError,
    TipoImpuestoLicorInUseError,
    TipoImpuestoLicorInvalidDataError,
    TipoImpuestoLicorNotFoundError,
    TipoImpuestoLicorPermissionError,
    TipoImpuestoLicorRequiredFieldError,
    TipoImpuestoLicorUpdateError,
    TipoImpuestoLicorValidationError,
)
from ewoa.inventory.models.tasa_impuestos import (
    DianIbuaImpuesto,
    DianIbuaTarifa,
    DianIcuiTarifa,
    DianImpuestoCigarrilloTarifa,
    DianImpuestoLicorTarifa,
    DianMotivoNotaAjusteDocSoporte,
    DianMotivosNotasDC,
    DianTarifaInc,
    DianTarifaIva,
    DianTiposImpuestoLicorTipo,
    DianTiposOperaciones,
)
from ewoa.inventory.serializers.tasa_impuestos import (
    DianIbuaImpuestoSerializer,
    DianIbuaTarifaSerializer,
    DianIcuiTarifaSerializer,
    DianImpuestoCigarrilloTarifaSerializer,
    DianImpuestoLicorTarifaReadSerializer,
    DianImpuestoLicorTarifaSerializer,
    DianMotivoNotaAjusteDocSoporteSerializer,
    DianMotivosNotasDCDisplaySerializer,
    DianMotivosNotasDCSerializer,
    DianTarifaIncSerializer,
    DianTarifaIvaSerializer,
    DianTiposImpuestoLicorTipoSerializer,
    DianTiposOperacionesSerializer,
)
from ewoa.inventory.services.ibua_cabecera_services import IbuaCabeceraService
from ewoa.inventory.services.ibua_services import IbuaService
from ewoa.inventory.services.icui_services import IcuiService
from ewoa.inventory.services.tarifa_impuesto_cigarrillo_services import (
    TarifaImpuestoCigarrilloService,
)
from ewoa.inventory.services.tarifa_impuesto_licor_services import (
    TarifaImpuestoLicorService,
)
from ewoa.inventory.services.tarifa_inc_services import TarifaIncService
from ewoa.inventory.services.tarifa_iva_services import TasaImpuestoService
from ewoa.inventory.services.tipo_impuesto_licor_services import (
    TipoImpuestoLicorService,
)
from ewoa.utils.permissions import get_dynamic_permissions


class BaseTasaImpuestoMixin:
    """Mixin para ViewSets de tasas de impuesto que consolida el manejo común.

    Las subclases deben definir:
    - exception_classes: Tupla con las clases de excepción específicas
    - service_methods: Dict con nombres de métodos del servicio ('create', 'update', 'delete', 'retrieve')
    - retrieve_message: Mensaje para el retrieve
    """

    exception_classes = ()
    service_methods = {}
    retrieve_message = "Información de tarifa"

    def list(self, request, *args, **kwargs):
        """
        Listar tarifas con validación de permisos.
        """
        try:
            # Validar permisos antes de listar
            self.service_class.validate_permissions(request.user, "read")
            # Si tiene permisos, usar el método por defecto
            return super().list(request, *args, **kwargs)
        except tuple(self.exception_classes) as e:
            # Si es una excepción conocida, devolver su formato estándar
            if hasattr(e, "detail") and hasattr(e, "status_code"):
                return Response(e.detail, status=e.status_code)
            # Si no, re-raise
            raise

    def create(self, request, *args, **kwargs):
        """
        Crear nueva tarifa usando el servicio.
        """
        try:
            serializer = self.get_serializer(data=request.data)
            create_method = getattr(
                self.service_class, self.service_methods.get("create", "create")
            )
            result = create_method(user=request.user, serializer=serializer)
            return Response(result, status=status.HTTP_201_CREATED)
        except self.exception_classes as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, *args, **kwargs):
        """
        Actualizar tarifa usando el servicio.
        """
        try:
            instance = self.get_object()
        except self.queryset.model.DoesNotExist:
            # Buscar la clase de error NotFound correspondiente
            not_found_error = next(
                (exc for exc in self.exception_classes if "NotFound" in exc.__name__),
                None,
            )
            if not_found_error:
                raise not_found_error()

        try:
            serializer = self.get_serializer(instance, data=request.data, partial=True)
            update_method = getattr(
                self.service_class, self.service_methods.get("update", "update")
            )
            # Obtener el nombre del parámetro de la firma del método
            sig = inspect.signature(update_method)
            param_names = list(sig.parameters.keys())
            # Buscar el parámetro que contiene 'id' (puede ser tasa_id, tarifa_id, etc.)
            id_param = next(
                (p for p in param_names if "id" in p.lower() and p != "user"), "tasa_id"
            )

            # Convertir pk a int si es necesario
            pk_value = int(kwargs.get("pk"))
            # Llamar al método con el nombre de parámetro correcto
            result = update_method(
                user=request.user, **{id_param: pk_value}, serializer=serializer
            )
            return Response(result, status=status.HTTP_200_OK)
        except self.exception_classes as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, *args, **kwargs):
        """
        Eliminar tarifa usando el servicio.
        """
        try:
            delete_method = getattr(
                self.service_class, self.service_methods.get("delete", "delete")
            )
            # Obtener el nombre del parámetro de la firma del método
            sig = inspect.signature(delete_method)
            param_names = list(sig.parameters.keys())
            # Buscar el parámetro que contiene 'id' (puede ser tasa_id, tarifa_id, etc.)
            id_param = next(
                (p for p in param_names if "id" in p.lower() and p != "user"), "tasa_id"
            )

            # Convertir pk a int si es necesario
            pk_value = int(kwargs.get("pk"))
            # Llamar al método con el nombre de parámetro correcto
            result = delete_method(user=request.user, **{id_param: pk_value})
            return Response(result, status=status.HTTP_200_OK)
        except self.exception_classes as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        """
        Obtener una tarifa específica.
        """
        try:
            retrieve_method = getattr(
                self.service_class, self.service_methods.get("retrieve", "get_by_id")
            )
            result = retrieve_method(request.user, pk)
            # El servicio devuelve el modelo directamente, no un dict
            serializer = self.get_serializer(result)
            return Response(
                {"message": self.retrieve_message, "data": serializer.data},
                status=status.HTTP_200_OK,
            )
        except self.exception_classes as e:
            return Response(e.detail, status=e.status_code)


class TarifaIvaViewSet(BaseTasaImpuestoMixin, SearchableMixin, CustomModelViewSet):
    serializer_class = DianTarifaIvaSerializer
    queryset = DianTarifaIva.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion"]
    search_date_fields = ["created_at"]
    import_model = ImportarCoreTarifaIva
    service_class = TasaImpuestoService
    exception_classes = (
        TasaImpuestoPermissionError,
        TasaImpuestoRequiredFieldError,
        TasaImpuestoValidationError,
        TasaImpuestoDuplicateError,
        TasaImpuestoCreateError,
        TasaImpuestoNotFoundError,
        TasaImpuestoInUseError,
        TasaImpuestoUpdateError,
        TasaImpuestoDeleteError,
    )
    service_methods = {
        "create": "create_tasa_impuesto",
        "update": "update_tasa_impuesto",
        "delete": "delete_tasa_impuesto",
        "retrieve": "get_tasa_impuesto_by_id",
    }
    retrieve_message = "Información de tarifa IVA"

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_diantarifaiva"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, DianTarifaIva, tipo_export="excel")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_diantarifaiva"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, DianTarifaIva)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_diantarifaiva"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_diantarifaiva"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_diantarifaiva"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)

    def _queryset_display_name_tarifa_iva_regimen(self):
        from ewoa.inventory.services.tarifa_iva_regimen import (
            empresa_es_responsable_de_iva,
            filtrar_tarifas_iva_queryset_por_regimen,
        )

        return filtrar_tarifas_iva_queryset_por_regimen(
            self.get_queryset(),
            responsable_iva=empresa_es_responsable_de_iva(),
        )

    @action(
        detail=False,
        methods=["get"],
        url_path="all-display-name",
        permission_classes=[DjangoModelPermissions],
    )
    def all_display_name(self, request):
        from ewoa.core.utils.dynamic_serializers import create_display_serializer

        permission_name = self.get_permission_name()
        permission_classes = [
            get_dynamic_permissions([permission_name], methods=["GET"])
        ]
        for permission_class in permission_classes:
            if not permission_class().has_permission(request, self):
                return Response(
                    {"detail": "No tiene permisos para realizar esta acción."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        queryset = self._queryset_display_name_tarifa_iva_regimen()
        DisplaySerializer = create_display_serializer(self.queryset.model)
        serializer = DisplaySerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[DjangoModelPermissions],
    )
    def search_display_name(self, request):
        from ewoa.core.utils.dynamic_serializers import create_display_serializer

        permission_name = self.get_permission_name()
        permission_classes = [
            get_dynamic_permissions([permission_name], methods=["GET"])
        ]
        for permission_class in permission_classes:
            if not permission_class().has_permission(request, self):
                return Response(
                    {"detail": "No tiene permisos para realizar esta acción."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        search = request.query_params.get("search", None)
        base_queryset = self._queryset_display_name_tarifa_iva_regimen()
        if search:
            queryset = base_queryset.filter(descripcion__unaccent=search)
        else:
            queryset = base_queryset.all()

        SearchSerializer = create_display_serializer(self.queryset.model)
        serializer = SearchSerializer(queryset, many=True)
        return Response(serializer.data)

    @action(
        detail=False,
        methods=["get"],
        url_path="search",
        permission_classes=[
            get_dynamic_permissions(["inventory.view_diantarifaiva"], methods=["GET"])
        ],
    )
    def search(self, request):
        """Búsqueda de tarifas IVA por descripción.

        Utiliza SearchableMixin que aplica el filtro en get_queryset() cuando hay un
        parámetro 'search' en query_params.
        """
        from ewoa.core.utils.dynamic_serializers import create_display_serializer

        queryset = self.get_queryset()

        # Usar el serializador de display dinámico
        DisplaySerializer = create_display_serializer(self.queryset.model)
        serializer = DisplaySerializer(queryset, many=True)

        return Response(serializer.data, status=status.HTTP_200_OK)


class TarifaIncViewSet(BaseTasaImpuestoMixin, SearchableMixin, CustomModelViewSet):
    serializer_class = DianTarifaIncSerializer
    queryset = DianTarifaInc.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion"]
    search_date_fields = ["created_at"]
    import_model = ImportarCoreTarifaInc
    service_class = TarifaIncService
    exception_classes = (
        TarifaIncPermissionError,
        TarifaIncRequiredFieldError,
        TarifaIncValidationError,
        TarifaIncDuplicateError,
        TarifaIncCreateError,
        TarifaIncNotFoundError,
        TarifaIncInUseError,
        TarifaIncUpdateError,
        TarifaIncDeleteError,
    )
    service_methods = {
        "create": "create_tarifa_inc",
        "update": "update_tarifa_inc",
        "delete": "delete_tarifa_inc",
        "retrieve": "get_tarifa_inc_by_id",
    }
    retrieve_message = "Información de tarifa INC"

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_diantarifainc"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, DianTarifaInc, tipo_export="excel")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_diantarifainc"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, DianTarifaInc)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_diantarifainc"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_diantarifainc"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_diantarifainc"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)

    @action(
        detail=False,
        methods=["get"],
        url_path="search",
        permission_classes=[
            get_dynamic_permissions(["inventory.view_diantarifainc"], methods=["GET"])
        ],
    )
    def search(self, request):
        """Búsqueda de tarifas INC por descripción.

        Utiliza SearchableMixin que aplica el filtro en get_queryset() cuando hay un
        parámetro 'search' en query_params.
        """
        from ewoa.core.utils.dynamic_serializers import create_display_serializer

        queryset = self.get_queryset()

        # Usar el serializador de display dinámico
        DisplaySerializer = create_display_serializer(self.queryset.model)
        serializer = DisplaySerializer(queryset, many=True)

        return Response(serializer.data, status=status.HTTP_200_OK)


class TarifaImpuestoIbuaDetalleViewSet(
    BaseTasaImpuestoMixin, SearchableMixin, CustomModelViewSet
):
    serializer_class = DianIbuaTarifaSerializer
    queryset = DianIbuaTarifa.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["anio"]
    search_date_fields = ["created_at"]
    import_model = ImportarCoreIbuaTarifa
    service_class = IbuaService
    exception_classes = (
        IbuaPermissionError,
        IbuaRequiredFieldError,
        IbuaValidationError,
        IbuaDuplicateError,
        IbuaCreateError,
        IbuaNotFoundError,
        IbuaInUseError,
        IbuaUpdateError,
        IbuaDeleteError,
    )
    service_methods = {
        "create": "create_tarifa_ibua",
        "update": "update_tarifa_ibua",
        "delete": "delete_tarifa_ibua",
        "retrieve": "get_tarifa_ibua_by_id",
    }
    retrieve_message = "Información de tarifa IBUA"

    def search_display_name(self, request):
        """
        Búsqueda específica para TarifaImpuestoIbuaDetalle que busca por año.
        """
        from ewoa.core.utils.dynamic_serializers import create_display_serializer

        search = request.query_params.get("search", None)
        if search:
            # Buscar por año o por descripción del rango de gramos
            queryset = self.queryset.filter(
                models.Q(anio__icontains=search)
                | models.Q(ibua_rango_gramo__descripcion__icontains=search)
            )

            # Usar el serializador de display dinámico
            DisplaySerializer = create_display_serializer(self.queryset.model)
            serializer = DisplaySerializer(queryset, many=True)

            return Response(serializer.data)
        else:
            # Si no hay búsqueda, retornar todos los registros
            DisplaySerializer = create_display_serializer(self.queryset.model)
            serializer = DisplaySerializer(self.queryset, many=True)
            return Response(serializer.data)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_dianibuatarifa"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, DianIbuaTarifa, tipo_export="excel", order_by="anio"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_dianibuatarifa"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, DianIbuaTarifa, order_by="anio")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_dianibuatarifa"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_dianibuatarifa"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_dianibuatarifa"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_dianibuatarifa"], methods=["GET"])
        ],
        url_path="por-anio/(?P<anio>[^/.]+)",
    )
    def por_anio(self, request, anio=None):
        """Obtener tarifas IBUA filtradas por año.

        URL: /api/inventario/tarifa-impuesto-ibua-detalle/por-anio/{anio}/
        """
        try:
            anio_int = int(anio)
        except (ValueError, TypeError):
            return Response(
                {
                    "message": "El año debe ser un número válido",
                    "errors": [
                        {
                            "code": "TARIBU_010",
                            "message": "El año debe ser un número válido",
                            "solution": "Proporcione un año válido (ej: 2025)",
                            "field": "anio",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Filtrar por año
        queryset = self.queryset.filter(anio=anio_int)
        # Aplicar paginación si está configurada
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(queryset, many=True)
        return Response(
            {
                "message": f"Tarifas IBUA para el año {anio_int}",
                "data": serializer.data,
                "count": queryset.count(),
            },
            status=status.HTTP_200_OK,
        )


class TarifaIbuaCabeceraViewSet(
    BaseTasaImpuestoMixin, SearchableMixin, CustomModelViewSet
):
    serializer_class = DianIbuaImpuestoSerializer
    queryset = DianIbuaImpuesto.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion"]
    search_date_fields = ["created_at"]
    import_model = ImportarCoreIbuaImpuesto
    service_class = IbuaCabeceraService
    exception_classes = (
        IbuaCabeceraPermissionError,
        IbuaCabeceraRequiredFieldError,
        IbuaCabeceraValidationError,
        IbuaCabeceraDuplicateError,
        IbuaCabeceraCreateError,
        IbuaCabeceraNotFoundError,
        IbuaCabeceraInUseError,
        IbuaCabeceraUpdateError,
        IbuaCabeceraDeleteError,
    )
    service_methods = {
        "create": "create_tarifa_ibua_cabecera",
        "update": "update_tarifa_ibua_cabecera",
        "delete": "delete_tarifa_ibua_cabecera",
        "retrieve": "get_tarifa_ibua_cabecera_by_id",
    }
    retrieve_message = "Información de tarifa IBUA"

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.view_dianibuaimpuesto"], methods=["GET"]
            )
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, DianIbuaImpuesto, tipo_export="excel")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.view_dianibuaimpuesto"], methods=["GET"]
            )
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, DianIbuaImpuesto)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.view_dianibuaimpuesto"], methods=["GET"]
            )
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.view_dianibuaimpuesto"], methods=["GET"]
            )
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.add_dianibuaimpuesto"], methods=["POST"]
            )
        ],
    )
    def importar(self, request):
        return self._importar(request)


class TarifaIcuiViewSet(BaseTasaImpuestoMixin, SearchableMixin, CustomModelViewSet):
    serializer_class = DianIcuiTarifaSerializer
    queryset = DianIcuiTarifa.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["anio"]
    search_date_fields = ["created_at"]
    import_model = ImportarCoreIcuiTarifa
    service_class = IcuiService
    exception_classes = (
        IcuiPermissionError,
        IcuiRequiredFieldError,
        IcuiValidationError,
        IcuiDuplicateError,
        IcuiCreateError,
        IcuiNotFoundError,
        IcuiInUseError,
        IcuiUpdateError,
        IcuiDeleteError,
    )
    service_methods = {
        "create": "create_tarifa_icui",
        "update": "update_tarifa_icui",
        "delete": "delete_tarifa_icui",
        "retrieve": "get_tarifa_icui_by_id",
    }
    retrieve_message = "Información de tarifa ICUI"

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_dianicuitarifa"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, DianIcuiTarifa, tipo_export="excel", order_by="anio"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_dianicuitarifa"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, DianIcuiTarifa, order_by="anio")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_dianicuitarifa"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_dianicuitarifa"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_dianicuitarifa"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_dianicuitarifa"], methods=["GET"])
        ],
    )
    def search_display_name(self, request):
        """
        Búsqueda específica para TarifaIcui que busca por año.
        """
        from ewoa.core.utils.dynamic_serializers import create_display_serializer

        search = request.query_params.get("search", None)
        if search:
            # Buscar por año (convertir a string para búsqueda)
            try:
                # Intentar convertir a entero si es un número
                anio_search = int(search)
                queryset = self.queryset.filter(anio=anio_search)
            except ValueError:
                # Si no es un número, buscar como string en el año
                queryset = self.queryset.filter(anio__icontains=search)

            # Usar el serializador de display dinámico
            DisplaySerializer = create_display_serializer(self.queryset.model)
            serializer = DisplaySerializer(queryset, many=True)

            return Response(serializer.data)
        else:
            # Si no hay búsqueda, retornar todos los registros
            DisplaySerializer = create_display_serializer(self.queryset.model)
            serializer = DisplaySerializer(self.queryset, many=True)
            return Response(serializer.data)


class DianMotivosNotasDCViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = DianMotivosNotasDCSerializer
    queryset = DianMotivosNotasDC.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = None
    search_fields = ["descripcion"]
    display_serializer_class = DianMotivosNotasDCDisplaySerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.request.query_params.get("tipo_nota"):
            queryset = queryset.filter(
                tipo_nota=self.request.query_params.get("tipo_nota")
            )
        return queryset

    def get_serializer_class(self):
        if self.action in ["list", "retrieve"]:
            return self.display_serializer_class
        return self.serializer_class


class DianTiposOperacionesViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = DianTiposOperacionesSerializer
    queryset = DianTiposOperaciones.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion"]


class DianMotivoNotaAjusteDocSoporteViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = DianMotivoNotaAjusteDocSoporteSerializer
    queryset = DianMotivoNotaAjusteDocSoporte.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion", "codigo"]


class TipoImpuestoLicorTipoViewSet(
    BaseTasaImpuestoMixin, SearchableMixin, CustomModelViewSet
):
    serializer_class = DianTiposImpuestoLicorTipoSerializer
    queryset = DianTiposImpuestoLicorTipo.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion"]
    search_date_fields = ["created_at"]
    service_class = TipoImpuestoLicorService
    exception_classes = (
        TipoImpuestoLicorPermissionError,
        TipoImpuestoLicorRequiredFieldError,
        TipoImpuestoLicorValidationError,
        TipoImpuestoLicorDuplicateError,
        TipoImpuestoLicorCreateError,
        TipoImpuestoLicorNotFoundError,
        TipoImpuestoLicorInUseError,
        TipoImpuestoLicorUpdateError,
        TipoImpuestoLicorDeleteError,
    )
    service_methods = {
        "create": "create_tipo_impuesto_licor",
        "update": "update_tipo_impuesto_licor",
        "delete": "delete_tipo_impuesto_licor",
        "retrieve": "get_tipo_impuesto_licor_by_id",
    }
    retrieve_message = "Información de Tipo de impuesto de licor"

    def list(self, request, *args, **kwargs):
        """
        Listar tipos de impuesto licor con validación de permisos.
        """
        try:
            # Validar permisos antes de listar
            TipoImpuestoLicorService.validate_permissions(request.user, "read")
            # Si tiene permisos, usar el método por defecto
            return super().list(request, *args, **kwargs)
        except TipoImpuestoLicorPermissionError as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.view_diantiposimpuestolicortipo"], methods=["GET"]
            )
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request,
            DianTiposImpuestoLicorTipo,
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.view_diantiposimpuestolicortipo"], methods=["GET"]
            )
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, DianTiposImpuestoLicorTipo)


class TarifaImpuestoLicorTarifaViewSet(
    BaseTasaImpuestoMixin, SearchableMixin, CustomModelViewSet
):
    serializer_class = DianImpuestoLicorTarifaSerializer
    queryset = DianImpuestoLicorTarifa.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    display_serializer_class = DianImpuestoLicorTarifaReadSerializer
    search_fields = ["anio"]
    search_date_fields = ["created_at"]
    service_class = TarifaImpuestoLicorService
    exception_classes = (
        TipoImpuestoLicorPermissionError,
        TipoImpuestoLicorRequiredFieldError,
        TipoImpuestoLicorValidationError,
        TipoImpuestoLicorDuplicateError,
        TipoImpuestoLicorCreateError,
        TipoImpuestoLicorNotFoundError,
        TipoImpuestoLicorInvalidDataError,
        TipoImpuestoLicorUpdateError,
        TipoImpuestoLicorDeleteError,
    )
    service_methods = {
        "create": "create_tarifa_impuesto_licor",
        "update": "update_tarifa_impuesto_licor",
        "delete": "delete_tarifa_impuesto_licor",
        "retrieve": "get_tarifa_impuesto_licor_by_id",
    }
    retrieve_message = "Información de Tarifa de impuesto de licor"

    def get_serializer_class(self):
        if self.action in ["list", "retrieve"]:
            return self.display_serializer_class
        return self.serializer_class

    def list(self, request, *args, **kwargs):
        """
        Listar tarifas de impuesto licor con validación de permisos.
        """
        try:
            TarifaImpuestoLicorService.validate_permissions(request.user, "read")
            return super().list(request, *args, **kwargs)
        except TipoImpuestoLicorPermissionError as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.view_dianimpuestolicortarifa"], methods=["GET"]
            )
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request,
            DianImpuestoLicorTarifa,
            tipo_export="excel",
            order_by="anio",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.view_dianimpuestolicortarifa"], methods=["GET"]
            )
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, DianImpuestoLicorTarifa, order_by="anio")


class TarifaImpuestoCigarrilloTarifaViewSet(
    BaseTasaImpuestoMixin, SearchableMixin, CustomModelViewSet
):
    serializer_class = DianImpuestoCigarrilloTarifaSerializer
    queryset = DianImpuestoCigarrilloTarifa.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["anio"]
    search_date_fields = ["created_at"]
    service_class = TarifaImpuestoCigarrilloService
    exception_classes = (
        TarifaImpuestoCigarrilloPermissionError,
        TarifaImpuestoCigarrilloRequiredFieldError,
        TarifaImpuestoCigarrilloValidationError,
        TarifaImpuestoCigarrilloDuplicateError,
        TarifaImpuestoCigarrilloCreateError,
        TarifaImpuestoCigarrilloNotFoundError,
        TarifaImpuestoCigarrilloInvalidDataError,
        TarifaImpuestoCigarrilloUpdateError,
        TarifaImpuestoCigarrilloDeleteError,
    )
    service_methods = {
        "create": "create_tarifa_impuesto_cigarrillo",
        "update": "update_tarifa_impuesto_cigarrillo",
        "delete": "delete_tarifa_impuesto_cigarrillo",
        "retrieve": "get_tarifa_impuesto_cigarrillo_by_id",
    }
    retrieve_message = "Información de Tarifa de impuesto cigarrillo"

    def list(self, request, *args, **kwargs):
        """
        Listar tarifas de impuesto cigarrillo con validación de permisos.
        """
        try:
            TarifaImpuestoCigarrilloService.validate_permissions(request.user, "read")
            return super().list(request, *args, **kwargs)
        except TarifaImpuestoCigarrilloPermissionError as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.view_dianimpuestocigarrillotarifa"], methods=["GET"]
            )
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request,
            DianImpuestoCigarrilloTarifa,
            tipo_export="excel",
            order_by="anio",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.view_dianimpuestocigarrillotarifa"], methods=["GET"]
            )
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(
            request, DianImpuestoCigarrilloTarifa, order_by="anio"
        )
