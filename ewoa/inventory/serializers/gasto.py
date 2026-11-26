"""Serializers — catálogo de gastos y categorías (HU-01)."""

from rest_framework import serializers

from ewoa.inventory.models.gasto import CategoriaGasto, Gasto
from ewoa.inventory.utils.s3_gastos import get_gasto_foto_presigned_url


class CategoriaGastoSerializer(serializers.ModelSerializer):
    class Meta:
        model = CategoriaGasto
        fields = [
            "id",
            "codigo",
            "nombre",
            "activo",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]


class CategoriaGastoWriteSerializer(serializers.Serializer):
    codigo = serializers.CharField(required=False, allow_blank=True, max_length=50)
    nombre = serializers.CharField(required=True, max_length=250)
    activo = serializers.BooleanField(required=False, default=True)


class GastoSerializer(serializers.ModelSerializer):
    categoria_id = serializers.IntegerField(
        source="categoria.id", read_only=True, allow_null=True
    )
    categoria_codigo = serializers.CharField(
        source="categoria.codigo", read_only=True, allow_null=True, default=None
    )
    categoria_nombre = serializers.SerializerMethodField()
    estado = serializers.SerializerMethodField()
    foto_url = serializers.SerializerMethodField()

    class Meta:
        model = Gasto
        fields = [
            "id",
            "codigo",
            "nombre",
            "categoria_id",
            "categoria_codigo",
            "categoria_nombre",
            "foto",
            "foto_url",
            "activo",
            "estado",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at", "foto"]

    def get_categoria_nombre(self, obj: Gasto) -> str:
        return obj.categoria_nombre

    def get_estado(self, obj: Gasto) -> str:
        return "Activo" if obj.activo else "Inactivo"

    def get_foto_url(self, obj: Gasto) -> str | None:
        return get_gasto_foto_presigned_url(getattr(obj, "foto", None))


class GastoWriteSerializer(serializers.Serializer):
    codigo = serializers.CharField(required=False, allow_blank=True, max_length=50)
    nombre = serializers.CharField(required=True, max_length=250)
    categoria_id = serializers.IntegerField(required=False, allow_null=True)
    activo = serializers.BooleanField(required=False, default=True)
    foto = serializers.CharField(required=False, allow_null=True, allow_blank=True)
