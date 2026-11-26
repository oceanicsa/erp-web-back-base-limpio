"""Serializers — formas de pago / cuentas contables."""

from rest_framework import serializers

from ewoa.contabilidad.models.forma_pago_cuenta_contable import FormaPagoCuentaContable


class FormaPagoCuentaContableSerializer(serializers.ModelSerializer):
    forma_pago = serializers.IntegerField(source="forma_pago_id", read_only=True)
    forma_pago_desc = serializers.CharField(read_only=True)
    clase_documento_desc = serializers.CharField(read_only=True)
    cuenta_contable = serializers.IntegerField(
        source="cuenta_contable_id",
        read_only=True,
    )
    cuenta_contable_cuenta = serializers.CharField(read_only=True)
    cuenta_contable_desc = serializers.CharField(read_only=True)
    clase_documento_naturaleza = serializers.CharField(read_only=True)
    clase_documento_naturaleza_desc = serializers.CharField(read_only=True)

    class Meta:
        model = FormaPagoCuentaContable
        fields = [
            "id",
            "forma_pago",
            "forma_pago_desc",
            "clase_documento",
            "clase_documento_desc",
            "clase_documento_naturaleza",
            "clase_documento_naturaleza_desc",
            "cuenta_contable",
            "cuenta_contable_cuenta",
            "cuenta_contable_desc",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class FormaPagoCuentaContableWriteSerializer(serializers.Serializer):
    forma_pago = serializers.IntegerField(required=False)
    clase_documento = serializers.IntegerField(required=False)
    cuenta_contable = serializers.IntegerField(required=False)


class FormaPagoCuentaContableCreateSerializer(serializers.Serializer):
    forma_pago = serializers.IntegerField()
    clase_documento = serializers.IntegerField()
    cuenta_contable = serializers.IntegerField()
