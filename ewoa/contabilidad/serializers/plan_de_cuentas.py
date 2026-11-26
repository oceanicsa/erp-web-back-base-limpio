# pylint: disable=duplicate-code
"""
Serializers — plan de cuentas.
"""

from rest_framework import serializers

from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas


class PlanDeCuentasSerializer(serializers.ModelSerializer):
    cuenta_padre_id = serializers.PrimaryKeyRelatedField(
        source="cuenta_padre",
        queryset=PlanDeCuentas.objects.all(),
        required=False,
        allow_null=True,
    )
    cuenta_padre_cuenta_contable = serializers.CharField(
        source="cuenta_padre.cuenta_contable",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = PlanDeCuentas
        fields = [
            "id",
            "cuenta_contable",
            "descripcion",
            "tipo_cuenta",
            "naturaleza",
            "requiere_nit",
            "requiere_centro_costo",
            "cuenta_padre_id",
            "cuenta_padre_cuenta_contable",
            "activo",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class PlanDeCuentasCreateSerializer(serializers.ModelSerializer):
    cuenta_padre_id = serializers.PrimaryKeyRelatedField(
        source="cuenta_padre",
        queryset=PlanDeCuentas.objects.all(),
        required=False,
        allow_null=True,
    )
    cuenta_contable = serializers.CharField(required=True, max_length=30)
    descripcion = serializers.CharField(required=True, max_length=250)
    tipo_cuenta = serializers.CharField(required=True, max_length=1)
    naturaleza = serializers.CharField(required=True, max_length=1)
    requiere_nit = serializers.BooleanField(required=True)
    requiere_centro_costo = serializers.BooleanField(required=True)

    class Meta:
        model = PlanDeCuentas
        fields = [
            "cuenta_contable",
            "descripcion",
            "tipo_cuenta",
            "naturaleza",
            "requiere_nit",
            "requiere_centro_costo",
            "cuenta_padre_id",
        ]


class PlanDeCuentasDeleteSerializer(
    serializers.Serializer
):  # pylint: disable=abstract-method
    remover_cuentas_hijas = serializers.BooleanField(required=False, default=False)


class PlanDeCuentasConvertirMayorSerializer(  # pylint: disable=abstract-method
    serializers.Serializer,
):
    descripcion_detalle = serializers.CharField(required=True, max_length=250)

    def validate_descripcion_detalle(self, value: str) -> str:
        value = (value or "").strip()
        if not value:
            raise serializers.ValidationError("Este campo es obligatorio.")
        return value


class PlanDeCuentasUpdateSerializer(serializers.ModelSerializer):
    cuenta_padre_id = serializers.PrimaryKeyRelatedField(
        source="cuenta_padre",
        queryset=PlanDeCuentas.objects.all(),
        required=False,
        allow_null=True,
    )
    cuenta_contable = serializers.CharField(required=True, max_length=30)
    descripcion = serializers.CharField(required=True, max_length=250)
    tipo_cuenta = serializers.CharField(required=True, max_length=1)
    naturaleza = serializers.CharField(required=True, max_length=1)
    requiere_nit = serializers.BooleanField(required=True)
    requiere_centro_costo = serializers.BooleanField(required=True)
    activo = serializers.BooleanField(required=False)

    class Meta:
        model = PlanDeCuentas
        fields = [
            "cuenta_contable",
            "descripcion",
            "tipo_cuenta",
            "naturaleza",
            "requiere_nit",
            "requiere_centro_costo",
            "cuenta_padre_id",
            "activo",
        ]
