from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.inventory.errors.errores_bodega import BodegaNotFoundError
from ewoa.pos.errors.errores_consecutivo_recibo_ingreso import (
    PosConsecutivoReciboIngresoConsecutivoInvalidoError,
    PosConsecutivoReciboIngresoDeleteAllError,
    PosConsecutivoReciboIngresoDuplicadoBodegaError,
    PosConsecutivoReciboIngresoNotFoundError,
    PosConsecutivoReciboIngresoPermissionError,
    PosConsecutivoReciboIngresoRequiredFieldError,
)
from ewoa.pos.errors.errores_seccion_bodega import PosSeccionBodegaBodegaInactivaError
from ewoa.pos.filters.consecutivo_recibo_ingreso import (
    PosConsecutivoReciboIngresoFilter,
)
from ewoa.pos.models.recibos_ingreso_egreso import PosConsecutivoReciboIngreso
from ewoa.pos.serializers.consecutivo_recibo_ingreso import (
    PosConsecutivoReciboIngresoReadSerializer,
)
from ewoa.pos.services.consecutivo_recibo_ingreso_services import (
    PosConsecutivoReciboIngresoService,
)
from ewoa.utils.permissions import get_dynamic_permissions


class PosConsecutivoReciboIngresoViewSet(SearchableMixin, ModelViewSet):
    """
    Consecutivo recibo ingreso.
    Listado: paginación, `search`, filtros y orden (mismo criterio que recibos / Pais).
    """

    serializer_class = PosConsecutivoReciboIngresoReadSerializer
    permission_classes = [DjangoModelPermissions]
    pagination_class = CustomPageNumberPagination
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    filterset_class = PosConsecutivoReciboIngresoFilter
    ordering_fields = ("id", "bodega_id", "consecutivo", "created_at", "updated_at")
    ordering = ("bodega__descripcion", "id")

    search_fields = [
        "consecutivo",
        "bodega__descripcion",
        "bodega__prefijo",
    ]
    search_date_fields = ["created_at", "updated_at"]

    queryset = PosConsecutivoReciboIngreso.objects.select_related("bodega")

    def create(self, request, *args, **kwargs):
        try:
            resultado = PosConsecutivoReciboIngresoService.crear(
                request.user, request.data
            )
            return Response(resultado, status=status.HTTP_201_CREATED)
        except (
            PosConsecutivoReciboIngresoPermissionError,
            PosConsecutivoReciboIngresoRequiredFieldError,
            PosConsecutivoReciboIngresoConsecutivoInvalidoError,
            PosConsecutivoReciboIngresoDuplicadoBodegaError,
            PosSeccionBodegaBodegaInactivaError,
        ) as error:
            return Response(error.detail, status=error.status_code)
        except BodegaNotFoundError as error:
            return Response(error.detail, status=error.status_code)

    def update(self, request, *args, **kwargs):
        try:
            resultado = PosConsecutivoReciboIngresoService.actualizar(
                request.user, int(kwargs["pk"]), request.data
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            PosConsecutivoReciboIngresoPermissionError,
            PosConsecutivoReciboIngresoRequiredFieldError,
            PosConsecutivoReciboIngresoConsecutivoInvalidoError,
            PosConsecutivoReciboIngresoNotFoundError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        try:
            resultado = PosConsecutivoReciboIngresoService.eliminar(
                request.user, int(kwargs["pk"])
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            PosConsecutivoReciboIngresoPermissionError,
            PosConsecutivoReciboIngresoNotFoundError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    def list(self, request, *args, **kwargs):
        try:
            PosConsecutivoReciboIngresoService.validar_permisos(request.user, "leer")
            return super().list(request, *args, **kwargs)
        except PosConsecutivoReciboIngresoPermissionError as error:
            return Response(error.detail, status=error.status_code)

    def retrieve(self, request, *args, **kwargs):
        try:
            resultado = PosConsecutivoReciboIngresoService.obtener_por_id(
                request.user, int(kwargs["pk"])
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            PosConsecutivoReciboIngresoPermissionError,
            PosConsecutivoReciboIngresoNotFoundError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    @action(
        detail=False,
        methods=["post"],
        url_path="delete-all",
        permission_classes=[
            get_dynamic_permissions(
                ["pos.delete_posconsecutivoreciboingreso"], methods=["POST"]
            )
        ],
    )
    def delete_all(self, request, *args, **kwargs):
        try:
            resultado = PosConsecutivoReciboIngresoService.delete_all(request)
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            PosConsecutivoReciboIngresoPermissionError,
            PosConsecutivoReciboIngresoDeleteAllError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["pos.view_posconsecutivoreciboingreso"], methods=["GET"]
            )
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request,
            PosConsecutivoReciboIngreso,
            order_by="bodega_id",
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["pos.view_posconsecutivoreciboingreso"], methods=["GET"]
            )
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(
            request, PosConsecutivoReciboIngreso, order_by="bodega_id"
        )
