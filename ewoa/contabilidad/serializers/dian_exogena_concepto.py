"""Serializers — concepto información exógena DIAN (tenant ERP)."""

from rest_framework import serializers

from ewoa.contabilidad.models.dian_exogena import (
    DianExogenaConcepto,
    DianExogenaConceptoComprobanteExcluir,
    DianExogenaConceptoCuentaDevolucion,
)


class DianExogenaConceptoComprobanteExcluirSerializer(serializers.ModelSerializer):
    tipo_comprobante = serializers.IntegerField(
        source="tipo_comprobante_id", read_only=True
    )
    tipo_comprobante_cod = serializers.CharField(
        source="tipo_comprobante.codigo",
        read_only=True,
    )
    tipo_de_documento_desc = serializers.CharField(
        source="tipo_comprobante.descripcion",
        read_only=True,
    )

    class Meta:
        model = DianExogenaConceptoComprobanteExcluir
        fields = (
            "tipo_comprobante",
            "tipo_comprobante_cod",
            "tipo_de_documento_desc",
        )


class DianExogenaConceptoCuentaDevolucionSerializer(serializers.ModelSerializer):
    cuenta_contable = serializers.IntegerField(
        source="cuenta_contable_id", read_only=True
    )
    cuenta_contable_cod = serializers.CharField(
        source="cuenta_contable.cuenta_contable",
        read_only=True,
    )
    cuenta_contable_desc = serializers.CharField(
        source="cuenta_contable.descripcion",
        read_only=True,
    )

    class Meta:
        model = DianExogenaConceptoCuentaDevolucion
        fields = (
            "cuenta_contable",
            "cuenta_contable_cod",
            "cuenta_contable_desc",
        )


class DianExogenaConceptoSerializer(serializers.ModelSerializer):
    formato = serializers.IntegerField(source="formato.formato", read_only=True)
    formato_desc = serializers.CharField(source="formato.descripcion", read_only=True)
    tercero_presentacion = serializers.IntegerField(
        source="tercero_presentacion_id",
        read_only=True,
        allow_null=True,
    )
    tercero_presentacion_nit = serializers.SerializerMethodField()
    tercero_presentacion_desc = serializers.SerializerMethodField()
    tipos_comprobantes_excluir = DianExogenaConceptoComprobanteExcluirSerializer(
        source="comprobantes_excluir",
        many=True,
        read_only=True,
    )
    cuentas_devolucion = DianExogenaConceptoCuentaDevolucionSerializer(
        many=True,
        read_only=True,
    )

    class Meta:
        model = DianExogenaConcepto
        fields = (
            "id",
            "formato",
            "formato_desc",
            "concepto",
            "descripcion",
            "tercero_presentacion",
            "tercero_presentacion_nit",
            "tercero_presentacion_desc",
            "aplica_cuantia_minima",
            "activo",
            "created_at",
            "updated_at",
            "tipos_comprobantes_excluir",
            "cuentas_devolucion",
        )
        read_only_fields = fields

    def get_tercero_presentacion_nit(self, obj: DianExogenaConcepto):
        if obj.tercero_presentacion_id and obj.tercero_presentacion:
            return obj.tercero_presentacion.identificacion
        return None

    def get_tercero_presentacion_desc(self, obj: DianExogenaConcepto):
        if obj.tercero_presentacion_id and obj.tercero_presentacion:
            return obj.tercero_presentacion.descripcion
        return None


class DianExogenaConceptoTenantUpdateSerializer(serializers.Serializer):
    tercero_presentacion = serializers.IntegerField(required=False, allow_null=True)
    aplica_cuantia_minima = serializers.BooleanField(required=False)
    tipos_comprobantes_excluir = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        allow_empty=True,
    )
    cuentas_devolucion = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        allow_empty=True,
    )
