"""Views — mapeo producto ↔ código de proveedor (XML compra)."""

from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.inventory.models.producto_tercero_mapeo import ProductoTerceroMapeo
from ewoa.inventory.serializers.producto_tercero_mapeo import (
    ProductoTerceroMapeoSerializer,
    ProductoTerceroMapeoWriteSerializer,
)
from ewoa.inventory.services.producto_tercero_mapeo_service import (
    ProductoTerceroMapeoError,
    ProductoTerceroMapeoService,
)


class ProductoTerceroMapeoViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = ProductoTerceroMapeoSerializer
    queryset = ProductoTerceroMapeo.objects.select_related("tercero", "producto").all()
    permission_classes = [DjangoModelPermissions]
    service_class = ProductoTerceroMapeoService
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    filterset_fields = ["tercero", "producto", "activo", "codigo_producto_proveedor"]
    pagination_class = CustomPageNumberPagination
    search_fields = [
        "codigo_producto_proveedor",
        "producto__codigo",
        "producto__descripcion",
        "tercero__identificacion",
        "tercero__descripcion",
    ]
    ordering = ["tercero_id", "codigo_producto_proveedor"]

    def create(self, request, *args, **kwargs):
        serializer = ProductoTerceroMapeoWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            result = ProductoTerceroMapeoService.crear_mapeo(
                request.user,
                tercero_id=data["tercero_id"],
                codigo_producto_proveedor=data["codigo_producto_proveedor"],
                producto_id=data["producto_id"],
                activo=data.get("activo", True),
            )
            return Response(result, status=status.HTTP_201_CREATED)
        except ProductoTerceroMapeoError as e:
            return Response(e.detail, status=e.status_code)

    def _payload_update(self, request, instance, partial: bool) -> dict:
        payload = {
            "tercero_id": instance.tercero_id,
            "codigo_producto_proveedor": instance.codigo_producto_proveedor,
            "producto_id": instance.producto_id,
            "activo": instance.activo,
        }
        for key in payload:
            if key in request.data:
                payload[key] = request.data[key]
            alias = (
                "tercero"
                if key == "tercero_id"
                else "producto" if key == "producto_id" else None
            )
            if alias and alias in request.data:
                payload[key] = request.data[alias]
        serializer = ProductoTerceroMapeoWriteSerializer(data=payload, partial=partial)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        data = self._payload_update(request, instance, partial=False)
        try:
            result = ProductoTerceroMapeoService.actualizar_mapeo(
                request.user,
                instance,
                tercero_id=data["tercero_id"],
                codigo_producto_proveedor=data["codigo_producto_proveedor"],
                producto_id=data["producto_id"],
                activo=data.get("activo", instance.activo),
            )
            return Response(result, status=status.HTTP_200_OK)
        except ProductoTerceroMapeoError as e:
            return Response(e.detail, status=e.status_code)

    def partial_update(self, request, *args, **kwargs):
        instance = self.get_object()
        data = self._payload_update(request, instance, partial=True)
        try:
            result = ProductoTerceroMapeoService.actualizar_mapeo(
                request.user,
                instance,
                tercero_id=data.get("tercero_id", instance.tercero_id),
                codigo_producto_proveedor=data.get(
                    "codigo_producto_proveedor", instance.codigo_producto_proveedor
                ),
                producto_id=data.get("producto_id", instance.producto_id),
                activo=data.get("activo", instance.activo),
            )
            return Response(result, status=status.HTTP_200_OK)
        except ProductoTerceroMapeoError as e:
            return Response(e.detail, status=e.status_code)
