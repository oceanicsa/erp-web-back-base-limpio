from django_filters import rest_framework as rf_filters
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.views.common import (
    CustomPageNumberPagination,
    FilteredModelReadViewSet,
)
from ewoa.core.utils.viewsets import DeleteMixin
from ewoa.inventory.api.filters import ConsecutivoFilter
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.consecutivos import Consecutivo
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.serializers.consecutivo import (
    ConsecutivoReadSerializer,
    ConsecutivoSerializer,
)
from ewoa.utils.permissions import get_dynamic_permissions


class ConsecutivoReadViewSet(FilteredModelReadViewSet):
    serializer_class = ConsecutivoReadSerializer
    queryset = Consecutivo.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    filterset_class = ConsecutivoFilter
    ordering_fields = ["id", "codigo", "descripcion"]


class ConsecutivoViewSet(DeleteMixin, viewsets.ModelViewSet):
    serializer_class = ConsecutivoSerializer
    queryset = Consecutivo.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_Consecutivo"], methods=["GET"])
        ],
    )
    def get_consecutivos_por_tipo_documento_o_bodega(self, request):
        tipo_documento = request.query_params.get("tipo_documento")
        bodega = request.query_params.get("bodega")

        consecutivos = Consecutivo.objects.all()

        if tipo_documento:
            tipo_documento = get_object_or_404(TipoDocumento, pk=tipo_documento)
            consecutivos = consecutivos.filter(tipo_documento=tipo_documento)

        if bodega:
            bodega = get_object_or_404(Bodega, pk=bodega)
            consecutivos = consecutivos.filter(bodega=bodega)

        serializer = ConsecutivoReadSerializer(consecutivos, many=True)
        response_data = {"data": serializer.data, "count": consecutivos.count()}
        return Response(response_data)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_Consecutivo"], methods=["GET"])
        ],
    )
    def get_consecutivos_por_bodega(self, request):
        bodega = request.query_params.get("bodega")
        if bodega:
            bodega = get_object_or_404(Bodega, pk=bodega)
            consecutivos = Consecutivo.objects.filter(bodega=bodega)
            serializer = ConsecutivoSerializer(consecutivos, many=True)
            return Response(serializer.data)
        else:
            return Response(
                {
                    "error": "Debe proporcionar un 'bodega' en los parámetros de consulta"
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
