from rest_framework import serializers


class FormaPagoReciboSugeridaQuerySerializer(serializers.Serializer):
    tercero = serializers.IntegerField(required=True, min_value=1)
    tipo_recibo = serializers.CharField(required=True, allow_blank=False, max_length=20)
