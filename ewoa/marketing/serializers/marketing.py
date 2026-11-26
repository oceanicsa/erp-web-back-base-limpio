"""Serializadores del módulo Servicio al Cliente."""

import re

from rest_framework import serializers

from ewoa.marketing.models.base import (
    TIPOS_CAMPANA_FIJAS,
    TipoCampaniaChoices,
    TipoDescuentoChoices,
)
from ewoa.marketing.models.configuracion import ConfiguracionMarketing
from ewoa.marketing.models.cupon import Cupon
from ewoa.marketing.models.envio import EnvioMarketing
from ewoa.marketing.models.evento import EventoCampaniaMarketing
from ewoa.marketing.models.opt_out import OptOutMarketing
from ewoa.marketing.models.plantilla import (
    VARIABLES_DISPONIBLES,
    PlantillaMensajeMarketing,
)
from ewoa.marketing.models.programa_cupon import ProgramaCuponVisita
from ewoa.marketing.models.progreso_cupon import ProgresoCuponVisita
from ewoa.marketing.models.regla import ReglaCampania
from ewoa.marketing.models.segmento import SegmentoMarketing
from ewoa.marketing.models.visita import VisitaCliente
from ewoa.marketing.services.plantilla_color_service import normalizar_color_hex
from ewoa.marketing.services.plantilla_service import (
    crear_plantilla,
    generar_codigo_unico_plantilla,
)

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


class ConfiguracionMarketingSerializer(serializers.ModelSerializer):
    """Solo remitente es editable por el tenant; el resto lo gestiona admin/sistema."""

    class Meta:
        model = ConfiguracionMarketing
        fields = [
            "id",
            "remitente_email",
            "remitente_nombre",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class PlantillaMensajeMarketingSerializer(serializers.ModelSerializer):
    variables_disponibles = serializers.SerializerMethodField(read_only=True)
    codigo = serializers.SlugField(required=False, allow_blank=True)
    tipo_campania = serializers.ChoiceField(
        choices=TipoCampaniaChoices.choices,
        required=False,
        default=TipoCampaniaChoices.FECHA_ESPECIAL,
    )

    class Meta:
        model = PlantillaMensajeMarketing
        fields = [
            "id",
            "codigo",
            "nombre",
            "tipo_campania",
            "asunto",
            "cuerpo",
            "color_primario",
            "activa",
            "variables_disponibles",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_variables_disponibles(self, obj) -> list:
        return list(VARIABLES_DISPONIBLES)

    def validate_color_primario(self, value):
        color = (value or normalizar_color_hex(None)).strip().upper()
        if not HEX_COLOR_RE.fullmatch(color):
            raise serializers.ValidationError(
                "Use un color hexadecimal de 6 dígitos (ej: #FF6F28)."
            )
        return color

    def validate(self, attrs):
        if not attrs.get("tipo_campania"):
            if self.instance is not None:
                attrs.pop("tipo_campania", None)
            else:
                attrs["tipo_campania"] = TipoCampaniaChoices.FECHA_ESPECIAL
        return attrs

    def create(self, validated_data):
        codigo = (validated_data.get("codigo") or "").strip()
        if codigo:
            validated_data["codigo"] = codigo
            return super().create(validated_data)
        return crear_plantilla(**validated_data)


class SegmentoMarketingSerializer(serializers.ModelSerializer):
    ciudad_nombre = serializers.CharField(source="ciudad.descripcion", read_only=True)
    etiquetas_display = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = SegmentoMarketing
        fields = [
            "id",
            "nombre",
            "activo",
            "ciudad",
            "ciudad_nombre",
            "etiquetas",
            "etiquetas_display",
            "compras_minimas",
            "dias_periodo_compras",
            "monto_minimo_ultima_compra",
            "created_at",
            "updated_at",
        ]

    def get_etiquetas_display(self, obj) -> list[str]:
        return list(obj.etiquetas.values_list("descripcion", flat=True))

    def validate(self, attrs):
        compras = attrs.get("compras_minimas")
        dias = attrs.get("dias_periodo_compras")
        instancia = self.instance
        if compras is None and instancia:
            compras = instancia.compras_minimas
        if dias is None and instancia:
            dias = instancia.dias_periodo_compras
        if (compras and not dias) or (dias and not compras):
            raise serializers.ValidationError(
                {
                    "compras_minimas": (
                        "Indique compras mínimas y días del periodo juntos."
                    )
                }
            )
        return attrs


class EventoCampaniaMarketingSerializer(serializers.ModelSerializer):
    tipo_display = serializers.CharField(source="get_tipo_display", read_only=True)
    tercero_nombre = serializers.CharField(
        source="tercero.nombre_persona_o_empresa", read_only=True
    )
    regla_nombre = serializers.CharField(source="regla.nombre", read_only=True)

    class Meta:
        model = EventoCampaniaMarketing
        fields = [
            "id",
            "tipo",
            "tipo_display",
            "tercero",
            "tercero_nombre",
            "regla",
            "regla_nombre",
            "envio",
            "cupon",
            "detalle",
            "created_at",
        ]
        read_only_fields = fields


class CuponSerializer(serializers.ModelSerializer):
    tercero_nombre = serializers.CharField(
        source="tercero.nombre_persona_o_empresa", read_only=True
    )
    regla_nombre = serializers.CharField(
        source="regla.nombre", read_only=True, allow_null=True
    )
    estado_display = serializers.CharField(source="get_estado_display", read_only=True)

    class Meta:
        model = Cupon
        fields = [
            "id",
            "codigo",
            "tercero",
            "tercero_nombre",
            "regla",
            "regla_nombre",
            "tipo_descuento",
            "valor_descuento",
            "vigencia_desde",
            "vigencia_hasta",
            "estado",
            "estado_display",
            "documento_redencion",
            "redimido_en",
            "created_at",
        ]
        read_only_fields = fields


class VisitaClienteSerializer(serializers.ModelSerializer):
    tercero_nombre = serializers.CharField(
        source="tercero.nombre_persona_o_empresa", read_only=True
    )
    origen_display = serializers.CharField(source="get_origen_display", read_only=True)

    class Meta:
        model = VisitaCliente
        fields = [
            "id",
            "tercero",
            "tercero_nombre",
            "fecha",
            "origen",
            "origen_display",
            "documento",
            "usuario",
            "consumida_en_cupon",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "origen",
            "origen_display",
            "usuario",
            "consumida_en_cupon",
            "created_at",
            "fecha",
        ]


class EnvioMarketingSerializer(serializers.ModelSerializer):
    tercero_nombre = serializers.CharField(
        source="tercero.nombre_persona_o_empresa", read_only=True
    )
    regla_nombre = serializers.CharField(source="regla.nombre", read_only=True)

    class Meta:
        model = EnvioMarketing
        fields = [
            "id",
            "tercero",
            "tercero_nombre",
            "regla",
            "regla_nombre",
            "cupon",
            "email",
            "asunto",
            "periodo_clave",
            "exito",
            "es_excedente",
            "entregado_en",
            "abierto_en",
            "abierto_veces",
            "clic_en",
            "clic_veces",
            "message_id",
            "error",
            "created_at",
        ]
        read_only_fields = fields


class OptOutMarketingSerializer(serializers.ModelSerializer):
    tercero_nombre = serializers.CharField(
        source="tercero.nombre_persona_o_empresa", read_only=True
    )

    class Meta:
        model = OptOutMarketing
        fields = ["id", "email", "tercero", "tercero_nombre", "motivo", "created_at"]
        read_only_fields = ["id", "created_at", "tercero_nombre"]


class RegistrarVisitaSerializer(serializers.Serializer):
    tercero = serializers.IntegerField(min_value=1)
    documento = serializers.IntegerField(required=False, allow_null=True, min_value=1)

    def validate(self, attrs):
        from ewoa.marketing.services.documento_marketing_service import (
            validar_documento_de_tercero,
        )

        try:
            validar_documento_de_tercero(attrs.get("documento"), attrs.get("tercero"))
        except ValueError as error:
            raise serializers.ValidationError({"documento": str(error)}) from error
        return attrs


class RedimirCuponSerializer(serializers.Serializer):
    codigo = serializers.CharField(max_length=20)
    documento = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    tercero = serializers.IntegerField(required=False, allow_null=True, min_value=1)

    def validate_codigo(self, value: str) -> str:
        return (value or "").strip().upper()

    def validate(self, attrs):
        from ewoa.marketing.services.documento_marketing_service import (
            validar_documento_de_tercero,
        )

        try:
            validar_documento_de_tercero(attrs.get("documento"), attrs.get("tercero"))
        except ValueError as error:
            raise serializers.ValidationError({"documento": str(error)}) from error
        return attrs


class ValidarCuponSerializer(serializers.Serializer):
    codigo = serializers.CharField(max_length=20)
    tercero = serializers.IntegerField(required=False, allow_null=True)

    def validate_codigo(self, value: str) -> str:
        return (value or "").strip().upper()


class PreviewPlantillaSerializer(serializers.Serializer):
    """Valores de muestra para previsualizar una plantilla sin enviar correo."""

    cliente = serializers.CharField(required=False, default="Cliente de prueba")
    empresa = serializers.CharField(required=False, allow_blank=True, default="")
    visitas = serializers.CharField(required=False, allow_blank=True, default="")
    dias_inactividad = serializers.CharField(
        required=False, allow_blank=True, default=""
    )


class CampanaMarketingSerializer(serializers.ModelSerializer):
    """Campaña fija por tipo (singleton)."""

    plantilla_nombre = serializers.CharField(source="plantilla.nombre", read_only=True)
    tipo_display = serializers.CharField(source="get_tipo_display", read_only=True)
    canal_display = serializers.CharField(source="get_canal_display", read_only=True)
    es_automatica = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = ReglaCampania
        fields = [
            "id",
            "nombre",
            "tipo",
            "tipo_display",
            "es_automatica",
            "canal",
            "canal_display",
            "plantilla",
            "plantilla_nombre",
            "activa",
            "tipo_descuento",
            "valor_descuento",
            "vigencia_cupon_dias",
            "dias_inactividad",
            "frecuencia_maxima_dias",
            "limite_redenciones_cliente",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "tipo",
            "created_at",
            "updated_at",
        ]

    def get_es_automatica(self, obj) -> bool:
        return obj.tipo == TipoCampaniaChoices.CUMPLEANOS

    def validate(self, attrs):
        tipo = attrs.get("tipo_descuento")
        if tipo is None and self.instance is not None:
            tipo = self.instance.tipo_descuento
        if tipo is None:
            tipo = TipoDescuentoChoices.PORCENTAJE

        valor = attrs.get("valor_descuento")
        if valor is None and self.instance is not None:
            valor = self.instance.valor_descuento

        if valor is not None and valor <= 0:
            raise serializers.ValidationError(
                {"valor_descuento": "El valor del descuento debe ser mayor a 0."}
            )
        if (
            tipo == TipoDescuentoChoices.PORCENTAJE
            and valor is not None
            and valor > 100
        ):
            raise serializers.ValidationError(
                {"valor_descuento": "El porcentaje no puede superar 100."}
            )
        return attrs


class ProgramaCuponVisitaSerializer(serializers.ModelSerializer):
    plantilla_nombre = serializers.CharField(source="plantilla.nombre", read_only=True)
    registro_display = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = ProgramaCuponVisita
        fields = [
            "id",
            "nombre",
            "visitas_requeridas",
            "beneficio",
            "tipo_descuento",
            "valor_descuento",
            "registro_automatico",
            "registro_display",
            "activo",
            "vigencia_cupon_dias",
            "plantilla",
            "plantilla_nombre",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_registro_display(self, obj) -> str:
        return "Automático" if obj.registro_automatico else "Manual"

    def validate(self, attrs):
        tipo = attrs.get("tipo_descuento")
        if tipo is None and self.instance is not None:
            tipo = self.instance.tipo_descuento
        if tipo is None:
            tipo = TipoDescuentoChoices.PORCENTAJE

        valor = attrs.get("valor_descuento")
        if valor is None and self.instance is not None:
            valor = self.instance.valor_descuento

        if valor is not None and valor <= 0:
            raise serializers.ValidationError(
                {"valor_descuento": "El valor del descuento debe ser mayor a 0."}
            )
        if (
            tipo == TipoDescuentoChoices.PORCENTAJE
            and valor is not None
            and valor > 100
        ):
            raise serializers.ValidationError(
                {"valor_descuento": "El porcentaje no puede superar 100."}
            )

        if valor is not None:
            if tipo == TipoDescuentoChoices.PORCENTAJE:
                attrs["beneficio"] = f"{valor}% de descuento"
            else:
                attrs["beneficio"] = f"${valor} de descuento"

        return attrs

    def validate_plantilla(self, plantilla):
        if (
            plantilla is not None
            and plantilla.tipo_campania != TipoCampaniaChoices.VISITAS
        ):
            raise serializers.ValidationError(
                "La plantilla debe ser de tipo Cupones por visitas."
            )
        return plantilla


class RegistrarVisitaProgramaSerializer(serializers.Serializer):
    tercero = serializers.IntegerField(min_value=1)
