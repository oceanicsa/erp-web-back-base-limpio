from io import BytesIO

from django.http import FileResponse, HttpResponse
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.informes_personalizables.catalogo import keys_campos_validos
from ewoa.informes_personalizables.errors import InformePersonalizableNotFoundError
from ewoa.informes_personalizables.models import EstructuraInforme
from ewoa.informes_personalizables.selectors.estructura_informe_selectors import (
    listar_por_usuario,
    obtener_de_usuario,
)
from ewoa.informes_personalizables.serializers.estructura_informe import (
    EstructuraInformeOutputSerializer,
    EstructuraInformeUpdateSerializer,
    EstructuraInformeWriteSerializer,
    _validar_layout,
)
from ewoa.informes_personalizables.services import (
    estructura_informe_service,
    informe_excel_service,
    informe_pdf_service,
    informe_query_service,
)
from ewoa.informes_personalizables.utils.archivos_descarga import (
    content_disposition_attachment,
    sanitizar_nombre_archivo,
)
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import parse_int_param


def _respuesta_pdf(pdf_bytes: bytes, nombre: str) -> FileResponse:
    return FileResponse(
        BytesIO(pdf_bytes),
        content_type="application/pdf",
        as_attachment=False,
        filename=sanitizar_nombre_archivo(nombre, "pdf"),
    )


def _respuesta_excel(excel_bytes: bytes, nombre: str) -> HttpResponse:
    response = HttpResponse(
        excel_bytes,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = content_disposition_attachment(nombre, "xlsx")
    return response


class EstructuraInformeViewSet(viewsets.ViewSet):
    permission_classes = [
        get_dynamic_permissions(
            ["informes_personalizables.view_estructurainforme"],
            methods=["GET"],
        )
    ]
    pagination_class = CustomPageNumberPagination

    def get_permissions(self):
        if self.action == "create":
            return [
                get_dynamic_permissions(
                    ["informes_personalizables.add_estructurainforme"],
                    methods=["POST"],
                )()
            ]
        if self.action in {"partial_update", "actualizar_estructura"}:
            return [
                get_dynamic_permissions(
                    ["informes_personalizables.change_estructurainforme"],
                    methods=["PATCH", "POST"],
                )()
            ]
        if self.action == "destroy":
            return [
                get_dynamic_permissions(
                    ["informes_personalizables.delete_estructurainforme"],
                    methods=["DELETE"],
                )()
            ]
        if self.action in {"ejecutar", "pdf", "excel", "pdf_preview"}:
            return [
                get_dynamic_permissions(
                    ["informes_personalizables.view_estructurainforme"],
                    methods=["GET", "POST"],
                )()
            ]
        return super().get_permissions()

    def _estructura(self, request, pk: int) -> EstructuraInforme:
        estructura = obtener_de_usuario(request.user, pk)
        if estructura is None:
            raise InformePersonalizableNotFoundError()
        return estructura

    def _filtros_override(self, request) -> dict:
        if request.method == "POST" and isinstance(request.data, dict):
            return request.data
        return request.query_params.dict()

    def _actualizar(self, request, pk=None):
        estructura = self._estructura(request, int(pk))
        serializer = EstructuraInformeUpdateSerializer(
            data=request.data, context={"estructura": estructura}, partial=True
        )
        serializer.is_valid(raise_exception=True)
        actualizada = estructura_informe_service.actualizar_estructura(
            request.user, estructura.id, serializer.validated_data
        )
        return Response({"data": EstructuraInformeOutputSerializer(actualizada).data})

    def list(self, request):
        qs = listar_por_usuario(request.user)
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(qs, request)
        data = EstructuraInformeOutputSerializer(page, many=True).data
        return Response(
            {
                "data": data,
                "count": (
                    paginator.page.paginator.count if page is not None else len(data)
                ),
                "next": paginator.get_next_link(),
                "previous": paginator.get_previous_link(),
            }
        )

    def retrieve(self, request, pk=None):
        estructura = self._estructura(request, int(pk))
        return Response({"data": EstructuraInformeOutputSerializer(estructura).data})

    def create(self, request):
        serializer = EstructuraInformeWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        estructura = estructura_informe_service.crear_estructura(
            request.user, serializer.validated_data
        )
        return Response(
            {"data": EstructuraInformeOutputSerializer(estructura).data},
            status=status.HTTP_201_CREATED,
        )

    def partial_update(self, request, pk=None):
        return self._actualizar(request, pk)

    def destroy(self, request, pk=None):
        estructura_informe_service.eliminar_estructura(request.user, int(pk))
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"], url_path="ejecutar")
    def ejecutar(self, request, pk=None):
        estructura = self._estructura(request, int(pk))
        page = parse_int_param(request.query_params, "page", default=1) or 1
        page_size = parse_int_param(request.query_params, "page_size", default=50) or 50
        resultado = informe_query_service.ejecutar(
            estructura,
            filtros_override=request.data if isinstance(request.data, dict) else {},
            page=page,
            page_size=page_size,
        )
        estructura_informe_service.marcar_ejecucion(estructura)
        return Response({"data": resultado})

    @action(detail=True, methods=["post"], url_path="pdf/preview")
    def pdf_preview(self, request, pk=None):
        estructura = self._estructura(request, int(pk))
        layout_override = None
        if isinstance(request.data, dict) and "layout_pdf" in request.data:
            layout_override = _validar_layout(
                request.data.get("layout_pdf"),
                keys_campos_validos(estructura.tabla_base),
            )
        pdf_bytes, nombre = informe_pdf_service.generar_pdf_bytes(
            estructura,
            request,
            preview=True,
            layout_override=layout_override,
        )
        return _respuesta_pdf(pdf_bytes, nombre)

    @action(detail=True, methods=["get", "post"], url_path="pdf")
    def pdf(self, request, pk=None):
        estructura = self._estructura(request, int(pk))
        override = self._filtros_override(request)
        pdf_bytes, nombre = informe_pdf_service.generar_pdf_bytes(
            estructura, request, override
        )
        estructura_informe_service.marcar_ejecucion(estructura)
        return _respuesta_pdf(pdf_bytes, nombre)

    @action(detail=True, methods=["get", "post"], url_path="excel")
    def excel(self, request, pk=None):
        estructura = self._estructura(request, int(pk))
        override = self._filtros_override(request)
        excel_bytes, nombre = informe_excel_service.generar_excel_bytes(
            estructura, override
        )
        estructura_informe_service.marcar_ejecucion(estructura)
        return _respuesta_excel(excel_bytes, nombre)

    @action(detail=True, methods=["post"], url_path="actualizar-estructura")
    def actualizar_estructura(self, request, pk=None):
        return self._actualizar(request, pk)
