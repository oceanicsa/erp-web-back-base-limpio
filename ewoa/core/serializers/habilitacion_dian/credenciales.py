"""Serializer de credenciales MUISCA del paso de resoluciones."""

from rest_framework import serializers


class GuardarCredencialDianHabilitacionSerializer(serializers.Serializer):
    """Valida el guardado de credenciales del portal MUISCA."""

    modo_login = serializers.ChoiceField(
        choices=["tercero", "propio"],
        default="tercero",
    )
    tipo_identificacion = serializers.CharField(max_length=20, default="13")
    nit_representante = serializers.CharField(max_length=30)
    nit_empresa = serializers.CharField(
        max_length=20,
        required=False,
        allow_blank=True,
        default="",
    )
    password = serializers.CharField(max_length=200)

    def validate(self, attrs):
        nit_empresa = (attrs.get("nit_empresa") or "").strip()
        nit_representante = (attrs.get("nit_representante") or "").strip()
        if attrs.get("modo_login") == "tercero" and not nit_empresa:
            raise serializers.ValidationError(
                {
                    "nit_empresa": (
                        "El NIT de la empresa es requerido para "
                        "login a nombre de un tercero."
                    )
                }
            )
        if not nit_representante:
            raise serializers.ValidationError(
                {"nit_representante": "El documento del representante es requerido."}
            )
        if not (attrs.get("password") or "").strip():
            raise serializers.ValidationError(
                {"password": "La contraseña del portal MUISCA es requerida."}
            )
        attrs["nit_empresa"] = nit_empresa
        attrs["nit_representante"] = nit_representante
        return attrs
