from decimal import Decimal

from rest_framework import serializers


class QrPublicOrderItemSerializer(serializers.Serializer):
    producto = serializers.IntegerField(min_value=1)
    cantidad = serializers.DecimalField(
        max_digits=12, decimal_places=4, min_value=0.0001
    )
    notas = serializers.CharField(required=False, allow_blank=True, max_length=500)


class QrPublicBootstrapInputSerializer(serializers.Serializer):
    sig = serializers.CharField(max_length=512)


class QrPublicOrderInputSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=64)
    items = QrPublicOrderItemSerializer(many=True, min_length=1)
    idempotency_key = serializers.CharField(
        required=False, allow_blank=True, max_length=128
    )


class QrPublicPagoIniciarSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=64)
    documento_id = serializers.IntegerField(min_value=1)
    propina = serializers.DecimalField(
        max_digits=18,
        decimal_places=2,
        required=False,
        default=Decimal("0"),
        min_value=0,
    )


class QrPublicPagoResumenSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=64)
    documento_id = serializers.IntegerField(min_value=1)


class QrPublicPagoCallbackSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=64)
    referencia = serializers.CharField(max_length=64)
    wompi_transaction_id = serializers.CharField(
        required=False, allow_blank=True, max_length=64
    )
