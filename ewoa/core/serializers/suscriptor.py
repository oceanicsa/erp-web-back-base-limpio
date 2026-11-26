from rest_framework import serializers

from ewoa.common.serializers.actividad_economica import (
    ActividadEconomicaDisplaySerializer,
)
from ewoa.common.serializers.pais import CiudadReadSerializer
from ewoa.common.serializers.regimen import RegimenDisplaySerializer
from ewoa.core.api.serializers import BaseDisplaySerializer
from ewoa.core.models.suscriptor import (
    Suscriptor,
    SuscriptorContacto,
    SuscriptorEmpresa,
    SuscriptorRestriccion,
)


class SuscriptorSerializer(serializers.ModelSerializer):
    class Meta:
        model = Suscriptor
        fields = [
            "id",
            "identificacion",
            "nombre",
            "telefono",
            "email",
            "direccion",
            "ciudad",
            "estado",
            "codigo_postal",
            "regimen",
            "actividad_economica",
            "demo_activo",
        ]


class SuscriptorDisplaySerializer(BaseDisplaySerializer):
    display_name = serializers.SerializerMethodField()

    def get_display_name(self, obj):
        return obj.nombre + " - " + obj.identificacion

    class Meta(BaseDisplaySerializer.Meta):
        model = Suscriptor


class SuscriptorReadSerializer(serializers.ModelSerializer):
    ciudad = CiudadReadSerializer()
    regimen = RegimenDisplaySerializer()
    actividad_economica = ActividadEconomicaDisplaySerializer()

    class Meta:
        model = Suscriptor
        fields = [
            "id",
            "identificacion",
            "nombre",
            "telefono",
            "email",
            "direccion",
            "ciudad",
            "codigo_postal",
            "regimen",
            "actividad_economica",
            "fecha_registro",
            "estado",
            "demo_activo",
            "demo_fecha_inicio",
            "demo_fecha_fin",
            "subdominio",
            "bd_host",
            "bd_schema",
            "bd_password_user",
            "bd_port",
            "bd_user_name",
        ]


class SuscriptorEmpresaSerializer(serializers.ModelSerializer):
    class Meta:
        model = SuscriptorEmpresa
        fields = [
            "id",
            "nit",
            "razon_social",
            "tipo_persona",
            "telefono",
            "email",
            "direccion",
            "ciudad",
            "regimen",
            "actividad_economica",
            "suscriptor",
            "activo",
            "es_empresa_principal",
            "ia_consultas_activo",
            "ia_limite_consultas_mensual",
            "ia_consultas_vigencia_hasta",
        ]


class SuscriptorEmpresaDisplaySerializer(BaseDisplaySerializer):
    display_name = serializers.SerializerMethodField()

    def get_display_name(self, obj):
        return obj.nit + " - " + obj.razon_social

    class Meta(BaseDisplaySerializer.Meta):
        model = SuscriptorEmpresa


class SuscriptorEmpresaReadSerializer(serializers.ModelSerializer):
    ciudad = CiudadReadSerializer()
    regimen = RegimenDisplaySerializer()
    actividad_economica = ActividadEconomicaDisplaySerializer()
    suscriptor = SuscriptorDisplaySerializer()

    class Meta:
        model = SuscriptorEmpresa
        fields = [
            "id",
            "suscriptor",
            "es_empresa_principal",
            "nit",
            "razon_social",
            "tipo_persona",
            "telefono",
            "email",
            "direccion",
            "ciudad",
            "regimen",
            "actividad_economica",
            "fecha_registro",
            "activo",
            "bd_host",
            "bd_schema",
            "bd_port",
            "ia_consultas_activo",
            "ia_limite_consultas_mensual",
            "ia_consultas_vigencia_hasta",
        ]


class SuscriptorContactoSerializer(serializers.ModelSerializer):
    class Meta:
        model = SuscriptorContacto
        fields = [
            "suscriptor",
            "nombre",
            "telefono",
            "email",
            "cargo",
        ]


class SuscriptorContactoDisplaySerializer(BaseDisplaySerializer):
    display_name = serializers.SerializerMethodField()

    def get_display_name(self, obj):
        return obj.nombre + " - " + obj.email

    class Meta(BaseDisplaySerializer.Meta):
        model = SuscriptorContacto


class SuscriptorContactoReadSerializer(serializers.ModelSerializer):
    suscriptor = SuscriptorDisplaySerializer()

    class Meta:
        model = SuscriptorContacto
        fields = [
            "id",
            "suscriptor",
            "nombre",
            "telefono",
            "email",
            "cargo",
            "activo",
        ]


class SuscriptorRestriccionSerializer(serializers.ModelSerializer):
    class Meta:
        model = SuscriptorRestriccion
        fields = [
            "suscriptor",
            "empresas_contratadas",
            "usuarios_contratados",
            "bodegas_contratadas",
            "empleados_contratados",
            "factura_contratadas",
        ]


class SuscriptorRestriccionDisplaySerializer(BaseDisplaySerializer):
    display_name = serializers.SerializerMethodField()

    def get_display_name(self, obj):
        return obj.id + " - " + obj.suscriptor.identificacion

    class Meta(BaseDisplaySerializer.Meta):
        model = SuscriptorRestriccion


class SuscriptorRestriccionReadSerializer(serializers.ModelSerializer):
    suscriptor = SuscriptorDisplaySerializer()

    class Meta:
        model = SuscriptorRestriccion
        fields = [
            "id",
            "suscriptor",
            "empresas_contratadas",
            "usuarios_contratados",
            "bodegas_contratadas",
            "empleados_contratados",
            "factura_contratadas",
            "activo",
        ]


class SuscriptorEmpresaMoverSerializer(serializers.Serializer):
    suscriptor_origen = SuscriptorDisplaySerializer()
    suscriptor_destino = SuscriptorDisplaySerializer()
    empresa_creada = SuscriptorEmpresaDisplaySerializer(required=False, allow_null=True)
    empresa_eliminada = SuscriptorEmpresaDisplaySerializer(
        required=False, allow_null=True
    )

    class Meta:
        fields = [
            "suscriptor_origen",
            "suscriptor_destino",
            "empresa_creada",
            "empresa_eliminada",
        ]
