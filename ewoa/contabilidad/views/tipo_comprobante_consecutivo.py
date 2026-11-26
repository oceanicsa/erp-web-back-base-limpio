"""API — consecutivos tipos de comprobante."""

from django.http import Http404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_tipo_comprobante import (
    TipoComprobanteInactivoError,
    TipoComprobanteNoEncontradoError,
)
from ewoa.contabilidad.errors.errores_tipo_comprobante_consecutivo import (
    TipoComprobanteConsecutivoDatoRequeridoError,
    TipoComprobanteConsecutivoDatosInvalidosError,
    TipoComprobanteConsecutivoExistenteError,
    TipoComprobanteConsecutivoNoEncontradoError,
    TipoComprobanteConsecutivoPermissionError,
)
from ewoa.contabilidad.models.tipo_comprobante_consecutivo import (
    TipoComprobanteConsecutivo,
)
from ewoa.contabilidad.serializers.tipo_comprobante_consecutivo import (
    TipoComprobanteConsecutivoCreateSerializer,
    TipoComprobanteConsecutivoSerializer,
    TipoComprobanteConsecutivoUpdateSerializer,
)
from ewoa.contabilidad.services.tipo_comprobante_consecutivo_service import (
    TipoComprobanteConsecutivoService,
)
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.utils.permissions import get_dynamic_permissions


class TipoComprobanteConsecutivoViewSet(CustomModelViewSet, viewsets.ModelViewSet):
    serializer_class = TipoComprobanteConsecutivoSerializer
    service_class = TipoComprobanteConsecutivoService
    permission_error_class = TipoComprobanteConsecutivoPermissionError
    pagination_class = CustomPageNumberPagination
    queryset = TipoComprobanteConsecutivo.objects.select_related(
        "tipo_comprobante",
        "bodega",
    ).all()
    http_method_names = ["get", "post", "put", "delete", "head", "options"]

    def get_serializer_class(self):
        if self.action == "create":
            return TipoComprobanteConsecutivoCreateSerializer
        if self.action == "update":
            return TipoComprobanteConsecutivoUpdateSerializer
        return TipoComprobanteConsecutivoSerializer

    def get_queryset(self):
        queryset = TipoComprobanteConsecutivo.objects.select_related(
            "tipo_comprobante",
            "bodega",
        )
        request = getattr(self, "request", None)
        if request is not None and request.query_params.get("ordering"):
            return queryset
        return queryset.order_by("tipo_comprobante__codigo", "bodega_id")

    def list(self, request, *args, **kwargs):
        try:
            TipoComprobanteConsecutivoService.validar_permiso_ver(user=request.user)
        except TipoComprobanteConsecutivoPermissionError as e:
            return Response(e.detail, status=e.status_code)

        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            paginated = self.get_paginated_response(serializer.data)
            paginated.data["message"] = "Consecutivos Tipos de Comprobantes"
            if "data" not in paginated.data:
                paginated.data["data"] = paginated.data.pop("results", serializer.data)
            return paginated

        serializer = self.get_serializer(queryset, many=True)
        return Response(
            {
                "message": "Consecutivos Tipos de Comprobantes",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def retrieve(self, request, *args, **kwargs):
        try:
            registro = TipoComprobanteConsecutivoService.obtener(
                user=request.user,
                registro_id=kwargs["pk"],
            )
        except TipoComprobanteConsecutivoPermissionError as e:
            return Response(e.detail, status=e.status_code)
        except TipoComprobanteConsecutivoNoEncontradoError as e:
            return Response(e.detail, status=e.status_code)

        serializer = self.get_serializer(registro)
        return Response(
            {
                "message": "Consecutivo Tipos de Comprobante",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def create(self, request, *args, **kwargs):
        try:
            registro = TipoComprobanteConsecutivoService.adicionar(
                user=request.user,
                payload=request.data,
            )
        except (
            TipoComprobanteConsecutivoPermissionError,
            TipoComprobanteConsecutivoDatoRequeridoError,
            TipoComprobanteConsecutivoDatosInvalidosError,
            TipoComprobanteConsecutivoExistenteError,
            TipoComprobanteNoEncontradoError,
            TipoComprobanteInactivoError,
            ContabilidadError,
        ) as e:
            return Response(e.detail, status=e.status_code)

        serializer = TipoComprobanteConsecutivoSerializer(registro)
        return Response(
            {
                "message": "Consecutivo creado exitosamente",
                "data": serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        try:
            registro = self.get_object()
        except (NotFound, Http404):
            error = TipoComprobanteConsecutivoNoEncontradoError()
            return Response(error.detail, status=error.status_code)

        try:
            registro = TipoComprobanteConsecutivoService.modificar(
                user=request.user,
                registro=registro,
                payload=request.data,
            )
        except (
            TipoComprobanteConsecutivoPermissionError,
            TipoComprobanteConsecutivoDatoRequeridoError,
            TipoComprobanteConsecutivoDatosInvalidosError,
        ) as e:
            return Response(e.detail, status=e.status_code)

        serializer = TipoComprobanteConsecutivoSerializer(registro)
        return Response(
            {
                "message": "Consecutivo modificado exitosamente",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def destroy(self, request, *args, **kwargs):
        try:
            registro = self.get_object()
        except (NotFound, Http404):
            error = TipoComprobanteConsecutivoNoEncontradoError()
            return Response(error.detail, status=error.status_code)

        datos_respuesta = self.get_serializer(registro).data
        try:
            TipoComprobanteConsecutivoService.eliminar(
                user=request.user,
                registro=registro,
            )
        except TipoComprobanteConsecutivoPermissionError as e:
            return Response(e.detail, status=e.status_code)

        return Response(
            {
                "message": "Consecutivo eliminado exitosamente",
                "data": datos_respuesta,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.view_tipocomprobanteconsecutivo"],
                methods=["GET"],
            )
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request,
            TipoComprobanteConsecutivo,
            order_by="tipo_comprobante__codigo",
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.view_tipocomprobanteconsecutivo"],
                methods=["GET"],
            )
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(
            request,
            TipoComprobanteConsecutivo,
            order_by="tipo_comprobante__codigo",
            tipo_export="pdf",
        )


TipoComprobanteConsecutivoViewSet.delete_all.url_path = "delete-all"
