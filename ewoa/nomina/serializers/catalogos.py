from rest_framework import serializers

from ewoa.core.api.serializers import BaseDisplaySerializer
from ewoa.nomina.models import (
    Cargo,
    DiaFestivo,
    EntidadNomina,
    NominaConcepto,
    NominaEmpresaConfig,
    RetiroMotivo,
    RiesgoArl,
    SubTipoCotizante,
    TablaRangoLey,
    TipoContrato,
    TipoCotizante,
    TipoNomina,
    ValorLey,
)


class TipoNominaSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipoNomina
        fields = "__all__"
        read_only_fields = ("uuid", "created_at", "updated_at")


class TipoNominaDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = TipoNomina


class TipoContratoSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipoContrato
        fields = "__all__"
        read_only_fields = ("uuid", "created_at", "updated_at")


class TipoContratoDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = TipoContrato


class TipoCotizanteSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipoCotizante
        fields = "__all__"
        read_only_fields = ("uuid", "created_at", "updated_at")


class TipoCotizanteDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = TipoCotizante


class SubTipoCotizanteSerializer(serializers.ModelSerializer):
    class Meta:
        model = SubTipoCotizante
        fields = "__all__"
        read_only_fields = ("uuid", "created_at", "updated_at")


class SubTipoCotizanteDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = SubTipoCotizante


class EntidadNominaSerializer(serializers.ModelSerializer):
    class Meta:
        model = EntidadNomina
        fields = "__all__"
        read_only_fields = ("uuid", "created_at", "updated_at")


class EntidadNominaDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = EntidadNomina


class RiesgoArlSerializer(serializers.ModelSerializer):
    class Meta:
        model = RiesgoArl
        fields = "__all__"
        read_only_fields = ("uuid", "created_at", "updated_at")


class RiesgoArlDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = RiesgoArl


class RetiroMotivoSerializer(serializers.ModelSerializer):
    class Meta:
        model = RetiroMotivo
        fields = "__all__"
        read_only_fields = ("uuid", "created_at", "updated_at")


class RetiroMotivoDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = RetiroMotivo


class CargoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Cargo
        fields = "__all__"
        read_only_fields = ("uuid", "created_at", "updated_at")


class CargoDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = Cargo


class ValorLeySerializer(serializers.ModelSerializer):
    descripcion = serializers.CharField(source="get_codigo_display", read_only=True)

    class Meta:
        model = ValorLey
        fields = (
            "id",
            "uuid",
            "codigo",
            "descripcion",
            "fecha",
            "valor",
            "activo",
            "observaciones",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("uuid", "created_at", "updated_at", "descripcion")


class ValorLeyDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = ValorLey


class DiaFestivoSerializer(serializers.ModelSerializer):
    class Meta:
        model = DiaFestivo
        fields = "__all__"
        read_only_fields = ("uuid", "created_at", "updated_at")


class DiaFestivoDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = DiaFestivo


class TablaRangoLeySerializer(serializers.ModelSerializer):
    class Meta:
        model = TablaRangoLey
        fields = "__all__"
        read_only_fields = ("uuid", "created_at", "updated_at")


class TablaRangoLeyDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = TablaRangoLey


class NominaConceptoSerializer(serializers.ModelSerializer):
    class Meta:
        model = NominaConcepto
        fields = "__all__"
        read_only_fields = (
            "id",
            "uuid",
            "created_at",
            "updated_at",
            "es_sistema",
            "emite_d2",
        )


class NominaConceptoDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = NominaConcepto


class NominaEmpresaConfigSerializer(serializers.ModelSerializer):
    class Meta:
        model = NominaEmpresaConfig
        fields = (
            "id",
            "exoneracion_114_1",
            "formato_bancolombia",
            "cuenta_pagadora",
            "tipo_cuenta_pagadora",
            "entidad_arl_defecto",
            "quincena_intereses_cesantias",
            "plantilla_certificado",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")
