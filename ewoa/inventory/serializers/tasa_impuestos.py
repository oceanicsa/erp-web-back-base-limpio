from rest_framework import serializers

from ewoa.core.api.serializers import BaseDisplaySerializer
from ewoa.inventory.models.tasa_impuestos import (
    DianIbuaImpuesto,
    DianIbuaTarifa,
    DianIcuiTarifa,
    DianImpuestoCigarrilloTarifa,
    DianImpuestoLicorTarifa,
    DianMotivoNotaAjusteDocSoporte,
    DianMotivosNotasDC,
    DianTarifaInc,
    DianTarifaIva,
    DianTiposImpuestoLicorTipo,
    DianTiposOperaciones,
)


class DianTarifaIvaSerializer(serializers.ModelSerializer):
    class Meta:
        """Clase Meta para el serializador DianTarifaIva."""

        model = DianTarifaIva
        fields = "__all__"


class DianTarifaIncSerializer(serializers.ModelSerializer):
    class Meta:
        """Clase Meta para el serializador DianTasaInc."""

        model = DianTarifaInc
        fields = "__all__"


class DianIbuaTarifaSerializer(serializers.ModelSerializer):
    class Meta:
        """Clase Meta para el serializador DianIbuaTarifa."""

        model = DianIbuaTarifa
        fields = "__all__"


class DianIbuaImpuestoSerializer(serializers.ModelSerializer):
    class Meta:
        """Clase Meta para el serializador DianIbuaImpuesto."""

        model = DianIbuaImpuesto
        fields = "__all__"


class DianIcuiTarifaSerializer(serializers.ModelSerializer):
    class Meta:
        """Clase Meta para el serializador DianIcuiTarifa."""

        model = DianIcuiTarifa
        fields = "__all__"


class DianIcuiTarifaDisplaySerializer(serializers.ModelSerializer):
    value = serializers.SerializerMethodField()
    display_name = serializers.SerializerMethodField()

    def get_value(self, obj):
        return obj.id

    def get_display_name(self, obj):
        return f"{obj.anio} - {obj.tarifa}"

    class Meta:
        model = DianIcuiTarifa
        fields = ["value", "display_name"]


class DianTarifaIvaDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = DianTarifaIva


class DianTarifaIncDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = DianTarifaInc


class DianMotivosNotasDCDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = DianMotivosNotasDC


class DianMotivosNotasDCSerializer(serializers.ModelSerializer):
    class Meta:
        """Clase Meta para el serializador DianMotivosNotasDC."""

        model = DianMotivosNotasDC
        fields = "__all__"


class DianTiposOperacionesSerializer(serializers.ModelSerializer):
    class Meta:
        """Clase Meta para el serializador DianTiposOperaciones."""

        model = DianTiposOperaciones
        fields = "__all__"


class DianMotivoNotaAjusteDocSoporteSerializer(serializers.ModelSerializer):
    class Meta:
        """Clase Meta para el serializador DianMotivoNotaAjusteDocSoporte."""

        model = DianMotivoNotaAjusteDocSoporte
        fields = "__all__"


class DianMotivoNotaAjusteDocSoporteDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = DianMotivoNotaAjusteDocSoporte


class DianTiposImpuestoLicorTipoSerializer(serializers.ModelSerializer):
    class Meta:
        """Clase Meta para el serializador DianTiposImpuestoLicorTipo."""

        model = DianTiposImpuestoLicorTipo
        fields = "__all__"


class DianTiposImpuestoLicorTipoDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = DianTiposImpuestoLicorTipo


class DianImpuestoLicorTarifaSerializer(serializers.ModelSerializer):
    class Meta:
        """Clase Meta para el serializador DianImpuestoLicorTarifa."""

        model = DianImpuestoLicorTarifa
        fields = "__all__"


class DianImpuestoLicorTarifaReadSerializer(serializers.ModelSerializer):
    impuesto_licor_tipo = DianTiposImpuestoLicorTipoDisplaySerializer()

    class Meta:
        model = DianImpuestoLicorTarifa
        fields = "__all__"


class DianImpuestoCigarrilloTarifaSerializer(serializers.ModelSerializer):
    class Meta:
        """Clase Meta para el serializador DianImpuestoCigarrilloTarifa."""

        model = DianImpuestoCigarrilloTarifa
        fields = "__all__"
