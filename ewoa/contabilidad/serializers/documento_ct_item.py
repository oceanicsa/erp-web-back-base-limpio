"""Serializers — ítems de documentos contables."""

from rest_framework import serializers

from ewoa.contabilidad.models.documento_ct_anulado_item import DocumentoCtAnuladoItem
from ewoa.contabilidad.models.documento_ct_item import DocumentoCtItem


class DocumentoCtItemCreateSerializer(serializers.Serializer):
    """Entrada POST; validación de reglas en DocumentoCtItemService."""

    documento = serializers.IntegerField(required=False, allow_null=True)
    cuenta_contable = serializers.IntegerField(required=False, allow_null=True)
    tercero = serializers.IntegerField(required=False, allow_null=True)
    centro_costo = serializers.IntegerField(required=False, allow_null=True)
    valor_movimiento = serializers.CharField(
        required=False, allow_blank=True, allow_null=True
    )
    debito_credito = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=1
    )
    tarifa_origen = serializers.DecimalField(
        required=False, allow_null=True, max_digits=20, decimal_places=6
    )
    valor_tarifa_origen = serializers.DecimalField(
        required=False, allow_null=True, max_digits=18, decimal_places=6
    )
    base_tarifa_origen = serializers.DecimalField(
        required=False, allow_null=True, max_digits=20, decimal_places=6
    )
    tarifa_iva_origen = serializers.DecimalField(
        required=False, allow_null=True, max_digits=20, decimal_places=6
    )
    observaciones = serializers.CharField(required=False, allow_blank=True)


class DocumentoCtItemUpdateSerializer(serializers.Serializer):
    """Entrada PUT; validación de reglas en DocumentoCtItemService."""

    cuenta_contable = serializers.IntegerField(required=False, allow_null=True)
    tercero = serializers.IntegerField(required=False, allow_null=True)
    centro_costo = serializers.IntegerField(required=False, allow_null=True)
    valor_movimiento = serializers.CharField(
        required=False, allow_blank=True, allow_null=True
    )
    debito_credito = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=1
    )
    tarifa_origen = serializers.CharField(
        required=False, allow_blank=True, allow_null=True
    )
    valor_tarifa_origen = serializers.CharField(
        required=False, allow_blank=True, allow_null=True
    )
    base_tarifa_origen = serializers.CharField(
        required=False, allow_blank=True, allow_null=True
    )
    tarifa_iva_origen = serializers.CharField(
        required=False, allow_blank=True, allow_null=True
    )
    observaciones = serializers.CharField(required=False, allow_blank=True)


class DocumentoCtItemSerializer(serializers.ModelSerializer):
    cuenta_contable_cod = serializers.CharField(
        source="cuenta_contable.cuenta_contable",
        read_only=True,
    )
    cuenta_contable_desc = serializers.CharField(
        source="cuenta_contable.descripcion",
        read_only=True,
    )
    tercero_identificacion = serializers.SerializerMethodField()
    tercero_desc = serializers.SerializerMethodField()
    centro_costo_desc = serializers.SerializerMethodField()

    class Meta:
        model = DocumentoCtItem
        fields = [
            "id",
            "documento",
            "numero_item",
            "cuenta_contable",
            "cuenta_contable_cod",
            "cuenta_contable_desc",
            "tercero",
            "tercero_identificacion",
            "tercero_desc",
            "centro_costo",
            "centro_costo_desc",
            "valor_movimiento",
            "debito_credito",
            "tarifa_origen",
            "valor_tarifa_origen",
            "base_tarifa_origen",
            "tarifa_iva_origen",
            "observaciones",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_tercero_identificacion(self, obj: DocumentoCtItem):
        if obj.tercero_id is None:
            return None
        return obj.tercero.identificacion

    def get_tercero_desc(self, obj: DocumentoCtItem):
        if obj.tercero_id is None:
            return None
        return obj.tercero.descripcion

    def get_centro_costo_desc(self, obj: DocumentoCtItem):
        if obj.centro_costo_id is None:
            return None
        return obj.centro_costo.descripcion


class DocumentoCtAnuladoItemSerializer(serializers.ModelSerializer):
    """Salida de ítems archivados; misma forma que DocumentoCtItemSerializer."""

    id = serializers.SerializerMethodField()
    documento = serializers.IntegerField(source="documento_id", read_only=True)
    cuenta_contable_cod = serializers.CharField(
        source="cuenta_contable.cuenta_contable",
        read_only=True,
    )
    cuenta_contable_desc = serializers.CharField(
        source="cuenta_contable.descripcion",
        read_only=True,
    )
    tercero_identificacion = serializers.SerializerMethodField()
    tercero_desc = serializers.SerializerMethodField()
    centro_costo_desc = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(source="item_created_at", read_only=True)
    updated_at = serializers.DateTimeField(source="item_updated_at", read_only=True)

    class Meta:
        model = DocumentoCtAnuladoItem
        fields = [
            "id",
            "documento",
            "numero_item",
            "cuenta_contable",
            "cuenta_contable_cod",
            "cuenta_contable_desc",
            "tercero",
            "tercero_identificacion",
            "tercero_desc",
            "centro_costo",
            "centro_costo_desc",
            "valor_movimiento",
            "debito_credito",
            "tarifa_origen",
            "valor_tarifa_origen",
            "base_tarifa_origen",
            "tarifa_iva_origen",
            "observaciones",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_id(self, obj: DocumentoCtAnuladoItem):
        if obj.item_id_origen is not None:
            return obj.item_id_origen
        return obj.pk

    def get_tercero_identificacion(self, obj: DocumentoCtAnuladoItem):
        if obj.tercero_id is None:
            return None
        return obj.tercero.identificacion

    def get_tercero_desc(self, obj: DocumentoCtAnuladoItem):
        if obj.tercero_id is None:
            return None
        return obj.tercero.descripcion

    def get_centro_costo_desc(self, obj: DocumentoCtAnuladoItem):
        if obj.centro_costo_id is None:
            return None
        return obj.centro_costo.descripcion
