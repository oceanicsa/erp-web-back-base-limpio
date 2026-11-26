"""Serializers para configuración OceanicIA por empresa."""

from rest_framework import serializers

from ewoa.ia.services.configuracion_service import CONTEXTO_NEGOCIO_MAX_LENGTH


class IaConfiguracionUsuarioSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    username = serializers.CharField()
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    email = serializers.CharField(allow_blank=True)
    habilitado_ia = serializers.BooleanField()


class IaConfiguracionReadSerializer(serializers.Serializer):
    contexto_negocio = serializers.CharField()
    contexto_negocio_max_length = serializers.IntegerField()
    habilitado_empresa = serializers.BooleanField()
    usuarios_habilitados_ids = serializers.ListField(child=serializers.IntegerField())
    usuarios = IaConfiguracionUsuarioSerializer(many=True)
    updated_at = serializers.CharField(allow_null=True)


class IaConfiguracionUpdateSerializer(serializers.Serializer):
    contexto_negocio = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=CONTEXTO_NEGOCIO_MAX_LENGTH,
    )
    usuarios_habilitados_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        allow_empty=True,
    )
    habilitado_empresa = serializers.BooleanField(required=False)
