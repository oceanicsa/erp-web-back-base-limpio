from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.inventory.errors.errores_bodega import BodegaNotFoundError
from ewoa.pos.errors.errores_seccion_bodega import (
    PosSeccionBodegaBodegaInactivaError,
    PosSeccionBodegaDatoInvalidoError,
    PosSeccionBodegaDescripcionDuplicadaError,
    PosSeccionBodegaEnUsoError,
    PosSeccionBodegaNotFoundError,
    PosSeccionBodegaPermissionError,
    PosSeccionBodegaRequiredFieldError,
)
from ewoa.pos.models.bodega_secciones import PosSeccionBodega
from ewoa.pos.serializers.seccion_bodega import PosSeccionBodegaReadSerializer
from ewoa.pos.services.seccion_bodega_services import PosSeccionBodegaService
from ewoa.utils.permissions import get_dynamic_permissions


class PosSeccionBodegaViewSet(ModelViewSet):
    """ViewSet para CRUD de Secciones Bodega POS."""

    queryset = PosSeccionBodega.objects.all()
    serializer_class = PosSeccionBodegaReadSerializer
    permission_classes = [DjangoModelPermissions]

    def create(self, request, *args, **kwargs):
        """POST /api/pos/secciones/"""
        try:
            result = PosSeccionBodegaService.create_seccion(request.user, request.data)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            PosSeccionBodegaPermissionError,
            PosSeccionBodegaRequiredFieldError,
            PosSeccionBodegaDatoInvalidoError,
            PosSeccionBodegaDescripcionDuplicadaError,
            PosSeccionBodegaBodegaInactivaError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, *args, **kwargs):
        """PUT /api/pos/secciones/{id}/"""
        try:
            result = PosSeccionBodegaService.update_seccion(
                request.user, kwargs.get("pk"), request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            PosSeccionBodegaPermissionError,
            PosSeccionBodegaRequiredFieldError,
            PosSeccionBodegaDatoInvalidoError,
            PosSeccionBodegaDescripcionDuplicadaError,
            PosSeccionBodegaNotFoundError,
            PosSeccionBodegaBodegaInactivaError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def partial_update(self, request, *args, **kwargs):
        """PATCH /api/pos/secciones/{id}/"""
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        """DELETE /api/pos/secciones/{id}/"""
        try:
            result = PosSeccionBodegaService.delete_seccion(
                request.user, kwargs.get("pk")
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            PosSeccionBodegaPermissionError,
            PosSeccionBodegaNotFoundError,
            PosSeccionBodegaEnUsoError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """GET /api/pos/secciones/?bodega=<id>&search=<texto>&page=<n>&page_size=<m>"""
        bodega_id = request.query_params.get("bodega") or request.data.get("bodega")
        search = request.query_params.get("search")
        try:
            page = request.query_params.get("page", 1)
            page_size = request.query_params.get("page_size", 20)

            try:
                page_int = max(1, int(page))
            except (TypeError, ValueError):
                page_int = 1

            try:
                page_size_int = int(page_size)
                if page_size_int <= 0:
                    page_size_int = 20
                page_size_int = min(page_size_int, 100)
            except (TypeError, ValueError):
                page_size_int = 20

            if not bodega_id:
                result = PosSeccionBodegaService.list_secciones_general(
                    request.user,
                    search=search,
                    page=page_int,
                    page_size=page_size_int,
                )
            else:
                result = PosSeccionBodegaService.list_secciones(
                    request.user,
                    bodega_id,
                    search=search,
                    page=page_int,
                    page_size=page_size_int,
                )

            return Response(result, status=status.HTTP_200_OK)
        except (BodegaNotFoundError,) as e:
            return Response(e.detail, status=e.status_code)
        except (
            PosSeccionBodegaPermissionError,
            PosSeccionBodegaRequiredFieldError,
            PosSeccionBodegaDatoInvalidoError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, *args, **kwargs):
        """GET /api/pos/secciones/{id}/"""
        try:
            result = PosSeccionBodegaService.get_seccion_by_id(
                request.user, kwargs.get("pk")
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            PosSeccionBodegaPermissionError,
            PosSeccionBodegaNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(detail=False, methods=["post"], url_path="delete-all")
    def delete_all(self, request, *args, **kwargs):
        """POST /api/pos/secciones/delete-all/"""
        try:
            result = PosSeccionBodegaService.delete_all_secciones(
                request.user, request=request
            )
            return Response(result, status=status.HTTP_200_OK)
        except PosSeccionBodegaPermissionError as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["pos.view_posseccionbodega"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, PosSeccionBodega, order_by="descripcion", tipo_export="excel"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["pos.view_posseccionbodega"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, PosSeccionBodega, order_by="descripcion")
