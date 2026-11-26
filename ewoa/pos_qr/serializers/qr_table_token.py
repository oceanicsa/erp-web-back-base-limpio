from rest_framework import serializers


class QrTableTokenMesaInputSerializer(serializers.Serializer):
    mesa = serializers.IntegerField(min_value=1, help_text="ID de PosSeccionMesa")


class QrTableTokenStaffReadSerializer(serializers.Serializer):
    mesa_id = serializers.IntegerField()
    mesa_descripcion = serializers.CharField()
    seccion_descripcion = serializers.CharField(allow_blank=True)
    token = serializers.CharField()
    qr_url_path = serializers.CharField()
    is_active = serializers.BooleanField()
    created_at = serializers.DateTimeField()
    regenerated_at = serializers.DateTimeField(allow_null=True)


class QrTableTokenValidatePublicSerializer(serializers.Serializer):
    valid = serializers.BooleanField()
    token = serializers.CharField()
    mesa = serializers.DictField()
    bodega = serializers.DictField()
    empresa = serializers.DictField()
    config = serializers.DictField(required=False)
