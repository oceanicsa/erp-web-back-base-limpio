"""Serializers del chat IA."""

import json

from rest_framework import serializers

from ewoa.ia.models import IaConversacion, IaMensaje
from ewoa.ia.models.conversacion import IaModuloActivo

_MAX_ACCION_PROPUESTA_BYTES = 32_000


class IaMensajeSerializer(serializers.ModelSerializer):
    class Meta:
        model = IaMensaje
        fields = ("id", "rol", "contenido", "metadata", "created_at")
        read_only_fields = fields


class IaConversacionListSerializer(serializers.ModelSerializer):
    ultimo_mensaje = serializers.SerializerMethodField()

    class Meta:
        model = IaConversacion
        fields = (
            "id",
            "modulo_activo",
            "titulo",
            "created_at",
            "updated_at",
            "ultimo_mensaje",
        )
        read_only_fields = fields

    def get_ultimo_mensaje(self, obj: IaConversacion) -> str | None:
        texto = getattr(obj, "ultimo_mensaje_texto", None)
        if texto is None:
            return None
        texto = texto or ""
        return texto[:120] + ("…" if len(texto) > 120 else "")


class IaConversacionReadSerializer(serializers.ModelSerializer):
    mensajes = IaMensajeSerializer(many=True, read_only=True)

    class Meta:
        model = IaConversacion
        fields = (
            "id",
            "modulo_activo",
            "titulo",
            "created_at",
            "updated_at",
            "mensajes",
        )
        read_only_fields = fields


class IaConversacionCreateSerializer(serializers.Serializer):
    modulo_activo = serializers.ChoiceField(
        choices=IaModuloActivo.choices,
        required=False,
        default=IaModuloActivo.GENERAL,
    )
    titulo = serializers.CharField(
        max_length=200, required=False, allow_blank=True, default=""
    )


class IaEnviarMensajeSerializer(serializers.Serializer):
    pregunta = serializers.CharField(max_length=4000, allow_blank=True, default="")
    confirmar_sql = serializers.BooleanField(required=False, default=False)
    sql_propuesto = serializers.CharField(required=False, allow_blank=True, default="")
    confirmar_accion = serializers.BooleanField(required=False, default=False)
    accion_propuesta = serializers.JSONField(required=False, default=dict)

    def validate(self, attrs):
        pregunta = (attrs.get("pregunta") or "").strip()
        confirmar_sql = bool(attrs.get("confirmar_sql"))
        confirmar_accion = bool(attrs.get("confirmar_accion"))
        modos = sum(
            [
                bool(pregunta),
                confirmar_sql,
                confirmar_accion,
            ]
        )
        if modos == 0:
            raise serializers.ValidationError(
                {
                    "pregunta": (
                        "Indique una pregunta, o confirme SQL, o confirme una acción."
                    )
                }
            )
        if modos > 1:
            raise serializers.ValidationError(
                {
                    "non_field_errors": (
                        "Envíe solo una de: pregunta, confirmar_sql o confirmar_accion."
                    )
                }
            )

        if confirmar_sql and not (attrs.get("sql_propuesto") or "").strip():
            raise serializers.ValidationError(
                {"sql_propuesto": "Requerido al confirmar SQL."}
            )

        if confirmar_accion:
            accion = attrs.get("accion_propuesta") or {}
            if not isinstance(accion, dict):
                raise serializers.ValidationError(
                    {"accion_propuesta": "Debe ser un objeto JSON."}
                )
            raw = json.dumps(accion, default=str)
            if len(raw.encode("utf-8")) > _MAX_ACCION_PROPUESTA_BYTES:
                raise serializers.ValidationError(
                    {
                        "accion_propuesta": (
                            f"Payload demasiado grande "
                            f"(máx {_MAX_ACCION_PROPUESTA_BYTES} bytes)."
                        )
                    }
                )
            if not str(accion.get("action_name") or "").strip():
                raise serializers.ValidationError(
                    {"accion_propuesta": "Debe incluir action_name."}
                )
            if "params" not in accion or not isinstance(accion.get("params"), dict):
                raise serializers.ValidationError(
                    {"accion_propuesta": "Debe incluir params (objeto)."}
                )

        attrs["pregunta"] = pregunta
        return attrs


class IaQuotaSerializer(serializers.Serializer):
    habilitado = serializers.BooleanField()
    limite_mensual = serializers.IntegerField(allow_null=True)
    consumo_periodo = serializers.IntegerField()
    disponibles = serializers.IntegerField(allow_null=True)
    bloqueado = serializers.BooleanField()
    mensaje = serializers.CharField(allow_blank=True)
    vigencia_hasta = serializers.CharField(allow_null=True, required=False)
    fuente_limite = serializers.CharField(allow_blank=True, required=False)
