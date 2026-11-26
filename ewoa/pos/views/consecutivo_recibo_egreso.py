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
from ewoa.pos.errors.errores_consecutivo_recibo_egreso import (
    PosConsecutivoReciboEgresoConsecutivoInvalidoError,
    PosConsecutivoReciboEgresoDeleteAllError,
    PosConsecutivoReciboEgresoDuplicadoBodegaError,
    PosConsecutivoReciboEgresoNotFoundError,
    PosConsecutivoReciboEgresoPermissionError,
    PosConsecutivoReciboEgresoRequiredFieldError,
)
from ewoa.pos.errors.errores_seccion_bodega import PosSeccionBodegaBodegaInactivaError
from ewoa.pos.filters.consecutivo_recibo_egreso import PosConsecutivoReciboEgresoFilter
from ewoa.pos.models.recibos_ingreso_egreso import PosConsecutivoReciboEgreso
from ewoa.pos.serializers.consecutivo_recibo_egreso import (
    PosConsecutivoReciboEgresoReadSerializer,
)
from ewoa.pos.services.consecutivo_recibo_egreso_services import (
    PosConsecutivoReciboEgresoService,
)
from ewoa.utils.permissions import get_dynamic_permissions


class PosConsecutivoReciboEgresoViewSet(SearchableMixin, ModelViewSet):
    """
    Consecutivo recibo egreso.
    Listado: paginación, `search`, filtros y orden (mismo criterio que ingreso).
    """

    serializer_class = PosConsecutivoReciboEgresoReadSerializer
    permission_classes = [DjangoModelPermissions]
    pagination_class = CustomPageNumberPagination
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    filterset_class = PosConsecutivoReciboEgresoFilter
    ordering_fields = ("id", "bodega_id", "consecutivo", "created_at", "updated_at")
    ordering = ("bodega__descripcion", "id")

    search_fields = [
        "consecutivo",
        "bodega__descripcion",
        "bodega__prefijo",
    ]
    search_date_fields = ["created_at", "updated_at"]

    queryset = PosConsecutivoReciboEgreso.objects.select_related("bodega")

    def create(self, request, *args, **kwargs):
        try:
            resultado = PosConsecutivoReciboEgresoService.crear(
                request.user, request.data
            )
            return Response(resultado, status=status.HTTP_201_CREATED)
        except (
            PosConsecutivoReciboEgresoPermissionError,
            PosConsecutivoReciboEgresoRequiredFieldError,
            PosConsecutivoReciboEgresoConsecutivoInvalidoError,
            PosConsecutivoReciboEgresoDuplicadoBodegaError,
            PosSeccionBodegaBodegaInactivaError,
        ) as error:
            return Response(error.detail, status=error.status_code)
        except BodegaNotFoundError as error:
            return Response(error.detail, status=error.status_code)

    def update(self, request, *args, **kwargs):
        try:
            resultado = PosConsecutivoReciboEgresoService.actualizar(
                request.user, int(kwargs["pk"]), request.data
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            PosConsecutivoReciboEgresoPermissionError,
            PosConsecutivoReciboEgresoRequiredFieldError,
            PosConsecutivoReciboEgresoConsecutivoInvalidoError,
            PosConsecutivoReciboEgresoNotFoundError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        try:
            resultado = PosConsecutivoReciboEgresoService.eliminar(
                request.user, int(kwargs["pk"])
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            PosConsecutivoReciboEgresoPermissionError,
            PosConsecutivoReciboEgresoNotFoundError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    def list(self, request, *args, **kwargs):
        try:
            PosConsecutivoReciboEgresoService.validar_permisos(request.user, "leer")
            return super().list(request, *args, **kwargs)
        except PosConsecutivoReciboEgresoPermissionError as error:
            return Response(error.detail, status=error.status_code)

    def retrieve(self, request, *args, **kwargs):
        try:
            resultado = PosConsecutivoReciboEgresoService.obtener_por_id(
                request.user, int(kwargs["pk"])
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            PosConsecutivoReciboEgresoPermissionError,
            PosConsecutivoReciboEgresoNotFoundError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    @action(
        detail=False,
        methods=["post"],
        url_path="delete-all",
        permission_classes=[
            get_dynamic_permissions(
                ["pos.delete_posconsecutivoreciboegreso"], methods=["POST"]
            )
        ],
    )
    def delete_all(self, request, *args, **kwargs):
        try:
            resultado = PosConsecutivoReciboEgresoService.delete_all(request)
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            PosConsecutivoReciboEgresoPermissionError,
            PosConsecutivoReciboEgresoDeleteAllError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["pos.view_posconsecutivoreciboegreso"], methods=["GET"]
            )
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request,
            PosConsecutivoReciboEgreso,
            order_by="bodega_id",
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["pos.view_posconsecutivoreciboegreso"], methods=["GET"]
            )
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(
            request, PosConsecutivoReciboEgreso, order_by="bodega_id"
        )
