"""Serializers — detalle activo fijo en Factura de Compra (HU-AF-03)."""

from __future__ import annotations

from rest_framework import serializers

from ewoa.contabilidad.models.activo_fijo_documento import ActivoFijoDocumento
from ewoa.contabilidad.utils.s3_activos_fijos import get_activo_fijo_foto_presigned_url


class ActivoFijoDocumentoSerializer(serializers.ModelSerializer):
    """Lectura de línea de activo fijo en FC."""

    activo_fijo_codigo = serializers.CharField(
        source="activo_fijo.codigo", read_only=True
    )
    activo_fijo_descripcion = serializers.CharField(
        source="activo_fijo.descripcion", read_only=True
    )
    activo_fijo_foto_url = serializers.SerializerMethodField()
    bodega_descripcion = serializers.CharField(
        source="bodega.descripcion", read_only=True, allow_null=True
    )

    class Meta:
        model = ActivoFijoDocumento
        fields = (
            "id",
            "documento_id",
            "activo_fijo_id",
            "activo_fijo_codigo",
            "activo_fijo_descripcion",
            "activo_fijo_foto_url",
            "bodega_id",
            "bodega_descripcion",
            "cantidad",
            "valor_unitario",
            "impuesto_iva_id",
            "porcentaje_iva",
            "valor_iva",
            "descuento_porcentaje",
            "descuento_valor",
            "descuento_total",
            "valor_total",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_activo_fijo_foto_url(self, obj: ActivoFijoDocumento):
        activo = getattr(obj, "activo_fijo", None)
        if activo is None:
            return None
        return get_activo_fijo_foto_presigned_url(getattr(activo, "foto", None))


class ActivoFijoDocumentoWriteSerializer(serializers.Serializer):
    """Payload de alta/edición (valores calculados se ignoran si vienen)."""

    documento_id = serializers.IntegerField(required=True)
    activo_fijo_id = serializers.IntegerField(required=True)
    bodega_id = serializers.IntegerField(required=True)
    cantidad = serializers.DecimalField(max_digits=20, decimal_places=6, required=True)
    valor_unitario = serializers.DecimalField(
        max_digits=18, decimal_places=6, required=True
    )
    impuesto_iva = serializers.IntegerField(required=False, allow_null=True)
    impuesto_iva_id = serializers.IntegerField(required=False, allow_null=True)
    porcentaje_iva = serializers.DecimalField(
        max_digits=8, decimal_places=4, required=False, allow_null=True
    )
    descuento_porcentaje = serializers.DecimalField(
        max_digits=8, decimal_places=4, required=False, default=0
    )
    descuento_valor = serializers.DecimalField(
        max_digits=18, decimal_places=6, required=False, default=0
    )
