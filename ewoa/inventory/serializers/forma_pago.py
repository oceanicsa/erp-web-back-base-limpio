from rest_framework import serializers

from ewoa.core.api.serializers import BaseDisplaySerializer
from ewoa.inventory.models.forma_pago import FormaDePago, FormaDePagoPlazo
from ewoa.inventory.serializers.medio_pago import MedioPagoDianSerializer


class FormaDePagoSerializerDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = FormaDePago


class FormaDePagoPlazoSerializer(serializers.ModelSerializer):
    dias = serializers.IntegerField(source="plazo")
    porc_valor = serializers.DecimalField(
        max_digits=5, decimal_places=2, source="porcentaje_valor"
    )
    porc_iva = serializers.DecimalField(
        max_digits=5, decimal_places=2, source="porcentaje_iva"
    )

    class Meta:
        model = FormaDePagoPlazo
        fields = ["dias", "porc_valor", "porc_iva"]


class FormaDePagoSerializer(serializers.ModelSerializer):
    plazos = serializers.SerializerMethodField()

    class Meta:
        model = FormaDePago
        fields = [
            "id",
            "descripcion",
            "activo",
            "solicitar_numero_autorizacion",
            "para_compras",
            "para_ventas",
            "es_efectivo",
            "medio_pago_dian",
            "metodo_pago_dian",
            "codigo_externo",
            "created_at",
            "updated_at",
            "plazos",
        ]

    def get_plazos(self, obj):
        """Obtener los plazos relacionados"""
        plazos = obj.plazos.all()
        return FormaDePagoPlazoSerializer(plazos, many=True).data


class FormaDePagoReadSerializer(FormaDePagoSerializer):
    plazos = FormaDePagoPlazoSerializer(many=True)
    medio_pago_dian = MedioPagoDianSerializer()

    class Meta(FormaDePagoSerializer.Meta):
        model = FormaDePago
        fields = "__all__"


class FormaDePagoDisplaySerializerPagosDatos(serializers.ModelSerializer):
    forma_pago = serializers.SerializerMethodField()
    forma_pago_desc = serializers.SerializerMethodField()
    predeterminada = serializers.SerializerMethodField()
    para_efectivo = serializers.SerializerMethodField()

    class Meta:
        model = FormaDePago
        fields = [
            "forma_pago",
            "forma_pago_desc",
            "predeterminada",
            "para_efectivo",
        ]

    def get_forma_pago(self, obj):
        """Obtener el ID de la forma de pago"""
        return obj.id

    def get_forma_pago_desc(self, obj):
        """Obtener la descripción de la forma de pago"""
        return obj.descripcion

    def get_predeterminada(self, obj):
        """Verificar si esta forma de pago es la predeterminada"""
        forma_pago_predeterminada_id = self.context.get("forma_pago_predeterminada_id")
        if forma_pago_predeterminada_id:
            return obj.id == forma_pago_predeterminada_id
        return False

    def get_para_efectivo(self, obj):
        """Verificar si esta forma de pago es para efectivo."""
        return bool(getattr(obj, "es_efectivo", False))
