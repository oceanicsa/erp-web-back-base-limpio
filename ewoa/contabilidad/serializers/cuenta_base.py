"""Serializers — cuentas con base (tenant)."""

from rest_framework import serializers

from ewoa.contabilidad.models.cuenta_base_retencion import CuentaBaseRetencion


class CuentaBaseRetencionSerializer(serializers.ModelSerializer):
    cuenta_contable = serializers.IntegerField(
        source="cuenta_contable_id",
        read_only=True,
    )
    cuenta_contable_cod = serializers.CharField(
        source="cuenta_contable.cuenta_contable",
        read_only=True,
    )
    cuenta_contable_desc = serializers.CharField(
        source="cuenta_contable.descripcion",
        read_only=True,
    )
    tipo_desc = serializers.SerializerMethodField()
    base = serializers.DecimalField(
        source="monto_minimo",
        max_digits=21,
        decimal_places=6,
        read_only=True,
    )

    class Meta:
        model = CuentaBaseRetencion
        fields = [
            "id",
            "cuenta_contable",
            "cuenta_contable_cod",
            "cuenta_contable_desc",
            "tipo",
            "tipo_desc",
            "fecha",
            "base",
            "porcentaje",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_tipo_desc(self, obj: CuentaBaseRetencion) -> str:
        return obj.get_tipo_display()


class CuentaBaseRetencionCreateSerializer(serializers.Serializer):
    cuenta_contable = serializers.IntegerField(required=False, allow_null=True)
    tipo = serializers.IntegerField(required=False, allow_null=True)
    fecha = serializers.CharField(
        required=False,
        allow_null=True,
        allow_blank=True,
    )
    base = serializers.DecimalField(
        max_digits=21,
        decimal_places=6,
        required=False,
        allow_null=True,
    )
    porcentaje = serializers.DecimalField(
        max_digits=21,
        decimal_places=6,
        required=False,
        allow_null=True,
    )


class CuentaBaseRetencionUpdateSerializer(serializers.Serializer):
    cuenta_contable = serializers.IntegerField(required=False, allow_null=True)
    tipo = serializers.IntegerField(required=False, allow_null=True)
    fecha = serializers.CharField(
        required=False,
        allow_null=True,
        allow_blank=True,
    )
    base = serializers.CharField(
        required=False,
        allow_null=True,
        allow_blank=True,
    )
    porcentaje = serializers.CharField(
        required=False,
        allow_null=True,
        allow_blank=True,
    )
