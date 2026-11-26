"""
Serializers para POST comanda KDS (entrada y forma de respuesta).
"""

from rest_framework import serializers

from ewoa.inventory.models.documentos import (
    DocumentoItem,
    KdsEstadoItemsDocumentoChoices,
    KdsModoServicioChoices,
)
from ewoa.pos.models.kds import EstadoPreparacionChoices


class DocumentoComandaPrepararItemSerializer(serializers.Serializer):
    documento_item_id = serializers.IntegerField(required=True, min_value=1)
    estado_preparacion = serializers.IntegerField(
        required=False,
        default=EstadoPreparacionChoices.PREPARADO,
        help_text="0=Pendiente, 1=Preparado/Listo. Por defecto 1 (compatibilidad).",
    )

    def validate_estado_preparacion(self, value):
        valid = {c.value for c in EstadoPreparacionChoices}
        if value not in valid:
            raise serializers.ValidationError(
                f"Valor inválido. Permitidos: {sorted(valid)}"
            )
        return value


class DocumentoComandaPrepararTodosItemsSerializer(serializers.Serializer):
    kds_seccion_id = serializers.IntegerField(
        required=False,
        min_value=1,
        help_text=(
            "Si se envía, solo marca líneas pendientes cuyo grupo pertenece "
            "a esta sección KDS."
        ),
    )


class DocumentoComandaInputSerializer(serializers.Serializer):
    kds_estado_items = serializers.IntegerField(required=False)
    kds_pedido_completado = serializers.BooleanField(required=False)
    kds_modo_servicio = serializers.IntegerField(required=False)
    mesa_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=1,
        help_text="ID PosSeccionMesa; null quita la mesa del documento.",
    )

    def validate_kds_estado_items(self, value):
        valid = {c.value for c in KdsEstadoItemsDocumentoChoices}
        if value not in valid:
            raise serializers.ValidationError(
                f"Valor inválido. Permitidos: {sorted(valid)}"
            )
        return value

    def validate_kds_modo_servicio(self, value):
        valid = {c.value for c in KdsModoServicioChoices}
        if value not in valid:
            raise serializers.ValidationError(
                f"Valor inválido. Permitidos: {sorted(valid)}"
            )
        return value


class DocumentoComandaItemSerializer(serializers.ModelSerializer):
    """Ítems comandados en esta petición (forma de respuesta acordada)."""

    bodega = serializers.IntegerField(source="bodega_id", read_only=True)
    bodega_desc = serializers.CharField(
        source="bodega.descripcion", read_only=True, default=""
    )
    producto = serializers.IntegerField(source="producto_id", read_only=True)
    producto_desc = serializers.CharField(
        source="producto.descripcion", read_only=True, default=""
    )
    cantidad = serializers.DecimalField(max_digits=20, decimal_places=6, read_only=True)
    precio_unitario = serializers.DecimalField(
        max_digits=18, decimal_places=6, read_only=True
    )
    precio_total = serializers.DecimalField(
        max_digits=20, decimal_places=6, read_only=True
    )
    tot_gran_total = serializers.DecimalField(
        max_digits=20, decimal_places=6, read_only=True
    )
    observaciones = serializers.CharField(
        allow_null=True, allow_blank=True, read_only=True
    )

    class Meta:
        model = DocumentoItem
        fields = (
            "id",
            "numero_item",
            "bodega",
            "bodega_desc",
            "producto",
            "producto_desc",
            "cantidad",
            "precio_unitario",
            "precio_total",
            "tot_gran_total",
            "observaciones",
            "created_at",
            "updated_at",
        )
