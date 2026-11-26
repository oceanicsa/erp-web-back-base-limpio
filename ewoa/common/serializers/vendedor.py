from django.contrib.auth.hashers import make_password
from rest_framework import serializers

from ewoa.common.models.vendedor import Vendedores
from ewoa.core.api.serializers import BaseDisplaySerializer


class VendedorSerializer(serializers.ModelSerializer):
    """Contraseña: solo escritura; se persiste con make_password (nunca en texto plano)."""

    password = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=True,
        style={"input_type": "password"},
    )

    class Meta:
        model = Vendedores
        fields = "__all__"

    def create(self, validated_data):
        raw = validated_data.get("password", None)
        if raw is not None:
            if str(raw).strip() == "":
                # Store an unusable hash instead of plaintext empty string
                validated_data["password"] = make_password(None)
            else:
                validated_data["password"] = make_password(str(raw))
        return super().create(validated_data)

    def update(self, instance, validated_data):
        if "password" in validated_data:
            raw = validated_data.get("password", None)
            if raw is None or str(raw).strip() == "":
                # Keep contract: password is always stored as hash
                validated_data["password"] = make_password(None)
            else:
                validated_data["password"] = make_password(str(raw))
        return super().update(instance, validated_data)


class VendedorDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = Vendedores
