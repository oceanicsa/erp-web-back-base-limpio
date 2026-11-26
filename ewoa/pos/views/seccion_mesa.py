from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.inventory.errors.errores_bodega import BodegaNotFoundError
from ewoa.pos.errors.errores_seccion_bodega import (
    PosSeccionBodegaBodegaInactivaError,
    PosSeccionBodegaNotFoundError,
)
from ewoa.pos.errors.errores_seccion_mesa import (
    PosSeccionMesaDatoInvalidoError,
    PosSeccionMesaDescripcionDuplicadaError,
    PosSeccionMesaEnUsoError,
    PosSeccionMesaNotFoundError,
    PosSeccionMesaPermissionError,
    PosSeccionMesaRequiredFieldError,
)
from ewoa.pos.models.bodega_secciones import PosSeccionMesa
from ewoa.pos.serializers.seccion_mesa import PosSeccionMesaReadSerializer
from ewoa.pos.services.seccion_mesa_services import PosSeccionMesaService
from ewoa.utils.permissions import get_dynamic_permissions


class PosSeccionMesaViewSet(ModelViewSet):
    """ViewSet para CRUD de Mesas POS."""

    queryset = PosSeccionMesa.objects.all()
    serializer_class = PosSeccionMesaReadSerializer
    permission_classes = [DjangoModelPermissions]
    default_page_size = 20
    max_page_size = 100

    def create(self, request, *args, **kwargs):
        try:
            result = PosSeccionMesaService.create_mesa(request.user, request.data)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            PosSeccionMesaPermissionError,
            PosSeccionMesaRequiredFieldError,
            PosSeccionMesaDatoInvalidoError,
            PosSeccionMesaDescripcionDuplicadaError,
            PosSeccionBodegaBodegaInactivaError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, *args, **kwargs):
        try:
            result = PosSeccionMesaService.update_mesa(
                request.user, kwargs.get("pk"), request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            PosSeccionMesaPermissionError,
            PosSeccionMesaRequiredFieldError,
            PosSeccionMesaDatoInvalidoError,
            PosSeccionMesaDescripcionDuplicadaError,
            PosSeccionBodegaBodegaInactivaError,
            PosSeccionMesaNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        try:
            result = PosSeccionMesaService.delete_mesa(request.user, kwargs.get("pk"))
            return Response(result, status=status.HTTP_200_OK)
        except (
            PosSeccionMesaPermissionError,
            PosSeccionMesaNotFoundError,
            PosSeccionMesaEnUsoError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """GET /api/pos/mesas/?bodega=<id>&seccion=<id>"""
        seccion_id = request.query_params.get("seccion") or request.data.get("seccion")
        bodega_id = request.query_params.get("bodega") or request.data.get("bodega")
        search = request.query_params.get("search")
        try:
            page = request.query_params.get("page", 1)
            page_size = request.query_params.get("page_size", self.default_page_size)

            try:
                page_int = max(1, int(page))
            except (TypeError, ValueError):
                page_int = 1

            try:
                page_size_int = int(page_size)
                if page_size_int <= 0:
                    page_size_int = self.default_page_size
                page_size_int = min(page_size_int, self.max_page_size)
            except (TypeError, ValueError):
                page_size_int = self.default_page_size

            result = PosSeccionMesaService.list_mesas(
                request.user,
                seccion_id=seccion_id,
                bodega_id=bodega_id,
                search=search,
                page=page_int,
                page_size=page_size_int,
            )

            return Response(result, status=status.HTTP_200_OK)
        except (
            PosSeccionMesaRequiredFieldError,
            PosSeccionMesaDatoInvalidoError,
            BodegaNotFoundError,
            PosSeccionBodegaNotFoundError,
            PosSeccionBodegaBodegaInactivaError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, *args, **kwargs):
        try:
            result = PosSeccionMesaService.get_mesa_by_id(
                request.user, kwargs.get("pk")
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            PosSeccionMesaPermissionError,
            PosSeccionMesaNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(detail=False, methods=["post"], url_path="delete-all")
    def delete_all(self, request, *_args, **_kwargs):
        try:
            result = PosSeccionMesaService.delete_all_mesas(
                request.user, request=request
            )
            return Response(result, status=status.HTTP_200_OK)
        except PosSeccionMesaPermissionError as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["pos.view_posseccionmesa"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, PosSeccionMesa, order_by="descripcion", tipo_export="excel"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["pos.view_posseccionmesa"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, PosSeccionMesa, order_by="descripcion")

    @action(
        detail=False,
        methods=["post"],
        url_path="crear-mesas-automaticas",
        permission_classes=[
            get_dynamic_permissions(["pos.add_posseccionmesa"], methods=["POST"])
        ],
    )
    def crear_mesas_automaticas(self, request):
        try:
            result = PosSeccionMesaService.crear_mesas_automaticas(
                request.user, request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            PosSeccionMesaPermissionError,
            PosSeccionMesaRequiredFieldError,
            PosSeccionMesaDatoInvalidoError,
            PosSeccionBodegaBodegaInactivaError,
        ) as e:
            return Response(e.detail, status=e.status_code)
