from django.core.paginator import EmptyPage, Paginator
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.inventory.errors.errores_bodega import BodegaNotFoundError
from ewoa.inventory.errors.errores_grupo import GrupoInactivoError, GrupoNotFoundError
from ewoa.pos.errors.errores_kds_seccion import (
    GrupoSeccionAsociadoError,
    KdsSeccionGruposRemovidosError,
    KdsSeccionNotFoundError,
    KdsSeccionPermissionError,
    KdsSeccionRequiredFieldError,
)
from ewoa.pos.models.kds import PosKdsSeccion
from ewoa.pos.serializers.kds_seccion import KdsSeccionReadSerializer
from ewoa.pos.services.kds_seccion_services import KdsSeccionService
from ewoa.utils.permissions import get_dynamic_permissions


class KdsSeccionViewSet(ModelViewSet):
    """ViewSet para CRUD de Secciones KDS."""

    queryset = PosKdsSeccion.objects.all()
    serializer_class = KdsSeccionReadSerializer
    permission_classes = [DjangoModelPermissions]
    default_page_size = 20
    max_page_size = 100

    def create(self, request, *args, **kwargs):
        """POST /api/pos/kds_secciones/"""
        try:
            result = KdsSeccionService.create_seccion(request.user, request.data)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            KdsSeccionPermissionError,
            KdsSeccionRequiredFieldError,
            KdsSeccionGruposRemovidosError,
            GrupoInactivoError,
            GrupoNotFoundError,
            GrupoSeccionAsociadoError,
            BodegaNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, *args, **kwargs):
        """PUT /api/pos/kds_secciones/{id}/"""
        try:
            result = KdsSeccionService.update_seccion(
                request.user, kwargs.get("pk"), request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            KdsSeccionPermissionError,
            KdsSeccionRequiredFieldError,
            KdsSeccionNotFoundError,
            GrupoInactivoError,
            GrupoNotFoundError,
            GrupoSeccionAsociadoError,
            BodegaNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def partial_update(self, request, *args, **kwargs):
        """PATCH /api/pos/kds_secciones/{id}/"""
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        """DELETE /api/pos/kds_secciones/{id}/"""
        try:
            result = KdsSeccionService.delete_seccion(request.user, kwargs.get("pk"))
            return Response(result, status=status.HTTP_200_OK)
        except (
            KdsSeccionPermissionError,
            KdsSeccionNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """GET /api/pos/kds_secciones/"""
        try:
            search = request.query_params.get("search")
            grupo_id = request.query_params.get("grupo")
            activo = request.query_params.get("activo")
            bodega_id = request.query_params.get("bodega")
            result = KdsSeccionService.list_secciones(
                request.user,
                search=search,
                grupo_id=grupo_id,
                activo=activo,
                bodega_id=bodega_id,
            )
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

            all_items = result.get("data", [])
            paginator = Paginator(all_items, page_size_int)
            try:
                page_obj = paginator.page(page_int)
            except EmptyPage:
                page_obj = (
                    paginator.page(paginator.num_pages) if paginator.num_pages else []
                )

            if paginator.num_pages:
                page_data = list(page_obj.object_list)
                page_number = page_obj.number
            else:
                page_data = []
                page_number = 1

            result["data"] = page_data
            result["pagination"] = {
                "count": len(all_items),
                "page": page_number,
                "page_size": page_size_int,
                "num_pages": paginator.num_pages,
                "next": (
                    page_number < paginator.num_pages if paginator.num_pages else False
                ),
                "previous": page_number > 1,
            }
            return Response(result, status=status.HTTP_200_OK)
        except KdsSeccionPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, *args, **kwargs):
        """GET /api/pos/kds_secciones/{id}/"""
        try:
            result = KdsSeccionService.get_seccion_by_id(request.user, kwargs.get("pk"))
            return Response(result, status=status.HTTP_200_OK)
        except (
            KdsSeccionPermissionError,
            KdsSeccionNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(detail=False, methods=["post"], url_path="delete-all")
    def delete_all(self, request, *args, **kwargs):
        """POST /api/pos/kds_secciones/delete-all/"""
        try:
            result = KdsSeccionService.delete_all_secciones(
                request.user, request=request
            )
            return Response(result, status=status.HTTP_200_OK)
        except KdsSeccionPermissionError as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["pos.view_poskdsseccion"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, PosKdsSeccion, order_by="descripcion", tipo_export="excel"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["pos.view_poskdsseccion"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, PosKdsSeccion, order_by="descripcion")

    @action(
        detail=False,
        methods=["get"],
        url_path="cargar_secciones_por_bodega_usuario",
        permission_classes=[
            get_dynamic_permissions(["pos.view_poskdsseccion"], methods=["GET"])
        ],
    )
    def cargar_secciones_por_bodega_usuario(self, request, *args, **kwargs):
        """
        GET /api/pos/kds_secciones/cargar_secciones_por_bodega_usuario/
        Retorna secciones KDS filtradas por la bodega predeterminada del usuario.
        """
        try:
            result = KdsSeccionService.list_secciones(
                user=request.user,
                activo=True,
            )
            return Response(result, status=status.HTTP_200_OK)
        except KdsSeccionPermissionError as e:
            return Response(e.detail, status=e.status_code)
