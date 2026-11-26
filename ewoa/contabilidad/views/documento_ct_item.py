"""API — ítems de documentos contables."""

from rest_framework import status, viewsets
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.errors.errores_centro_costo import CentroCostoNotFoundError
from ewoa.common.errors.errores_periodo import PeriodoClosedError, PeriodoNotFoundError
from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.contabilidad.errors.errores_contabilidad import (
    ContabilidadError,
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)
from ewoa.contabilidad.errors.errores_documento_ct import (
    DocumentoCtAnuladoError,
    DocumentoCtCerradoError,
    DocumentoCtDatoRequeridoError,
    DocumentoCtDatosInvalidosError,
    DocumentoCtItemNoEncontradoError,
    DocumentoCtNoEncontradoError,
    DocumentoCtPermissionError,
)
from ewoa.contabilidad.models.documento_ct_item import DocumentoCtItem
from ewoa.contabilidad.serializers.documento_ct_item import (
    DocumentoCtAnuladoItemSerializer,
    DocumentoCtItemCreateSerializer,
    DocumentoCtItemSerializer,
    DocumentoCtItemUpdateSerializer,
)
from ewoa.contabilidad.services.documento_ct_item_service import DocumentoCtItemService
from ewoa.core.utils.viewsets import CustomModelViewSet


class DocumentoCtItemViewSet(CustomModelViewSet, viewsets.ModelViewSet):
    serializer_class = DocumentoCtItemSerializer
    queryset = DocumentoCtItem.objects.select_related(
        "documento",
        "cuenta_contable",
        "tercero",
        "centro_costo",
    ).all()
    permission_classes = [DjangoModelPermissions]
    pagination_class = CustomPageNumberPagination
    permission_error_class = DocumentoCtPermissionError
    http_method_names = ["get", "post", "put", "delete", "head", "options"]

    def list(self, request, *args, **kwargs):
        try:
            queryset = DocumentoCtItemService.consultar(
                user=request.user,
                query_params=request.query_params,
            )
        except (
            DocumentoCtPermissionError,
            DocumentoCtDatoRequeridoError,
            DocumentoCtDatosInvalidosError,
            DocumentoCtNoEncontradoError,
        ) as error:
            return self._respuesta_error(error)

        serializer_class = (
            DocumentoCtAnuladoItemSerializer
            if DocumentoCtItemService.documento_consulta_anulado(request.query_params)
            else DocumentoCtItemSerializer
        )

        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = serializer_class(page, many=True)
            paginated = self.get_paginated_response(serializer.data)
            paginated.data["message"] = "Items Documento"
            if "data" not in paginated.data:
                paginated.data["data"] = paginated.data.pop("results", serializer.data)
            return paginated

        serializer = serializer_class(queryset, many=True)
        return Response(
            {
                "message": "Items Documento",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def retrieve(self, request, *args, **kwargs):
        try:
            item = DocumentoCtItemService.obtener(
                user=request.user,
                item_id=int(kwargs["pk"]),
            )
        except (
            DocumentoCtPermissionError,
            DocumentoCtItemNoEncontradoError,
        ) as error:
            return self._respuesta_error(error)

        return Response(
            {
                "message": "Item Documento",
                "data": DocumentoCtItemSerializer(item).data,
            },
            status=status.HTTP_200_OK,
        )

    def _respuesta_error(self, error):
        detail = getattr(error, "detail", None)
        status_code = getattr(error, "status_code", status.HTTP_400_BAD_REQUEST)
        return Response(detail, status=status_code)

    def _serializar_item(self, item):
        item = (
            DocumentoCtItem.objects.select_related(
                "documento",
                "cuenta_contable",
                "tercero",
                "centro_costo",
            )
            .filter(pk=item.pk)
            .first()
        )
        return DocumentoCtItemSerializer(item).data

    def create(self, request, *args, **kwargs):
        input_serializer = DocumentoCtItemCreateSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        try:
            item = DocumentoCtItemService.adicionar(
                user=request.user,
                payload=input_serializer.validated_data,
            )
        except (
            DocumentoCtPermissionError,
            DocumentoCtDatoRequeridoError,
            DocumentoCtDatosInvalidosError,
            DocumentoCtNoEncontradoError,
            DocumentoCtCerradoError,
            DocumentoCtAnuladoError,
            PeriodoNotFoundError,
            PeriodoClosedError,
            PlanDeCuentasNoEncontradaError,
            PlanDeCuentasInactivaError,
            PlanDeCuentasTipoMovimientoRequeridaError,
            CentroCostoNotFoundError,
            ContabilidadError,
        ) as error:
            return self._respuesta_error(error)

        return Response(
            {
                "message": "Item creado exitosamente",
                "data": self._serializar_item(item),
            },
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        input_serializer = DocumentoCtItemUpdateSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        try:
            item = DocumentoCtItemService.modificar(
                user=request.user,
                item_id=int(kwargs["pk"]),
                payload=input_serializer.validated_data,
            )
        except (
            DocumentoCtPermissionError,
            DocumentoCtDatoRequeridoError,
            DocumentoCtDatosInvalidosError,
            DocumentoCtNoEncontradoError,
            DocumentoCtCerradoError,
            DocumentoCtAnuladoError,
            DocumentoCtItemNoEncontradoError,
            PeriodoNotFoundError,
            PeriodoClosedError,
            PlanDeCuentasNoEncontradaError,
            PlanDeCuentasInactivaError,
            PlanDeCuentasTipoMovimientoRequeridaError,
            CentroCostoNotFoundError,
            ContabilidadError,
        ) as error:
            return self._respuesta_error(error)

        return Response(
            {
                "message": "Item modificado exitosamente",
                "data": self._serializar_item(item),
            },
            status=status.HTTP_200_OK,
        )

    def destroy(self, request, *args, **kwargs):
        item = (
            DocumentoCtItem.objects.select_related(
                "documento",
                "cuenta_contable",
                "tercero",
                "centro_costo",
            )
            .filter(pk=kwargs["pk"])
            .first()
        )
        if item is None:
            error = DocumentoCtItemNoEncontradoError()
            return Response(error.detail, status=error.status_code)

        datos_respuesta = DocumentoCtItemSerializer(item).data
        try:
            DocumentoCtItemService.eliminar(
                user=request.user,
                item_id=int(kwargs["pk"]),
            )
        except (
            DocumentoCtPermissionError,
            DocumentoCtNoEncontradoError,
            DocumentoCtCerradoError,
            DocumentoCtAnuladoError,
            DocumentoCtItemNoEncontradoError,
            PeriodoNotFoundError,
            PeriodoClosedError,
        ) as error:
            return self._respuesta_error(error)

        return Response(
            {
                "message": "Item eliminado exitosamente",
                "data": datos_respuesta,
            },
            status=status.HTTP_200_OK,
        )
