"""Serializadores de respuesta para interfaz / revertir CxC (documentación funcional)."""

from rest_framework import serializers


class DocumentoInterfazCxcInterfazDataSerializer(serializers.Serializer):
    """Payload ``data`` tras POST …/documento/{id}/interfaz (incluye saldo)."""

    id = serializers.IntegerField()
    prefijo = serializers.CharField(allow_blank=True)
    numero_documento = serializers.IntegerField()
    fecha = serializers.CharField(allow_null=True)
    fecha_vencimiento = serializers.CharField(allow_null=True)
    tercero = serializers.IntegerField(allow_null=True)
    tercero_nit = serializers.CharField(allow_null=True, allow_blank=True)
    tercero_desc = serializers.CharField(allow_null=True, allow_blank=True)
    forma_de_pago = serializers.IntegerField(allow_null=True)
    forma_de_pago_desc = serializers.CharField(allow_null=True, allow_blank=True)
    observaciones = serializers.CharField(allow_blank=True)
    saldo = serializers.CharField()
    created_at = serializers.CharField(allow_null=True)
    updated_at = serializers.CharField(allow_null=True)


class DocumentoInterfazCxcRevertirDataSerializer(serializers.Serializer):
    """Payload ``data`` tras POST …/documento/{id}/revertir-interfaz (sin saldo)."""

    id = serializers.IntegerField()
    prefijo = serializers.CharField(allow_blank=True)
    numero_documento = serializers.IntegerField()
    fecha = serializers.CharField(allow_null=True)
    fecha_vencimiento = serializers.CharField(allow_null=True)
    tercero = serializers.IntegerField(allow_null=True)
    tercero_nit = serializers.CharField(allow_null=True, allow_blank=True)
    tercero_desc = serializers.CharField(allow_null=True, allow_blank=True)
    forma_de_pago = serializers.IntegerField(allow_null=True)
    forma_de_pago_desc = serializers.CharField(allow_null=True, allow_blank=True)
    observaciones = serializers.CharField(allow_blank=True)
    created_at = serializers.CharField(allow_null=True)
    updated_at = serializers.CharField(allow_null=True)
