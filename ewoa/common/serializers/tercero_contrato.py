from django.core.exceptions import ValidationError
from django.db import transaction
from rest_framework import serializers

from ewoa.common.models.tercero import Tercero, TerceroContrato


class TerceroContratoSerializer(serializers.ModelSerializer):
    """Serializer para crear y actualizar contratos de terceros"""

    tercero_id = serializers.IntegerField(write_only=True, help_text="ID del tercero")
    tercero_nombre = serializers.CharField(
        source="tercero.nombre_persona_o_empresa", read_only=True
    )
    tercero_identificacion = serializers.CharField(
        source="tercero.identificacion", read_only=True
    )

    class Meta:
        model = TerceroContrato
        fields = [
            "id",
            "tercero_id",
            "tercero_nombre",
            "tercero_identificacion",
            "contrato",
            "fecha",
            "descripcion",
            "activo",
            "pactado_con_aiu",
            "porcentaje_administracion",
            "porcentaje_imprevistos",
            "porcentaje_utilidad",
            "observaciones",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_tercero_id(self, value):
        """Validar que el tercero existe"""
        try:
            Tercero.objects.get(id=value)
        except Tercero.DoesNotExist:
            raise serializers.ValidationError("El tercero especificado no existe.")
        return value

    def validate_fecha(self, value):
        """Validar formato de fecha"""
        if value and isinstance(value, str):
            try:
                from datetime import datetime

                return datetime.strptime(value, "%Y-%m-%d").date()
            except ValueError:
                raise serializers.ValidationError(
                    "Formato de fecha inválido. Use YYYY-MM-DD."
                )
        return value

    def validate_porcentaje_administracion(self, value):
        """Validar porcentaje de administración"""
        if value is not None and (value < 0 or value > 100):
            raise serializers.ValidationError("El porcentaje debe estar entre 0 y 100.")
        return value

    def validate_porcentaje_imprevistos(self, value):
        """Validar porcentaje de imprevistos"""
        if value is not None and (value < 0 or value > 100):
            raise serializers.ValidationError("El porcentaje debe estar entre 0 y 100.")
        return value

    def validate_porcentaje_utilidad(self, value):
        """Validar porcentaje de utilidad"""
        if value is not None and (value < 0 or value > 100):
            raise serializers.ValidationError("El porcentaje debe estar entre 0 y 100.")
        return value

    def validate(self, data):
        """Validaciones a nivel de objeto"""
        # Validar número de contrato único globalmente (sin importar el tercero)
        contrato = data.get("contrato")

        if contrato:
            # Buscar contratos con el mismo número (sin importar el tercero)
            queryset = TerceroContrato.objects.filter(contrato=contrato)

            # Si estamos actualizando, excluir el contrato actual
            if self.instance:
                queryset = queryset.exclude(id=self.instance.id)

            if queryset.exists():
                raise serializers.ValidationError(
                    {"contrato": "Ya existe un contrato con este número."}
                )

        # Validar que si pactado_con_aiu es True, los porcentajes no pueden ser todos cero
        pactado_con_aiu = data.get("pactado_con_aiu", False)
        if self.instance and "pactado_con_aiu" not in data:
            pactado_con_aiu = self.instance.pactado_con_aiu

        if pactado_con_aiu:
            porcentaje_administracion = data.get("porcentaje_administracion")
            porcentaje_imprevistos = data.get("porcentaje_imprevistos")
            porcentaje_utilidad = data.get("porcentaje_utilidad")

            # Si no se proporcionan en data, usar los valores del instance (para updates) o 0 (para creates)
            if self.instance:
                if porcentaje_administracion is None:
                    porcentaje_administracion = self.instance.porcentaje_administracion
                if porcentaje_imprevistos is None:
                    porcentaje_imprevistos = self.instance.porcentaje_imprevistos
                if porcentaje_utilidad is None:
                    porcentaje_utilidad = self.instance.porcentaje_utilidad
            else:
                # Para creates, si no se proporciona, usar 0 (valor por defecto del modelo)
                if porcentaje_administracion is None:
                    porcentaje_administracion = 0
                if porcentaje_imprevistos is None:
                    porcentaje_imprevistos = 0
                if porcentaje_utilidad is None:
                    porcentaje_utilidad = 0

            # Convertir a Decimal para comparación
            from decimal import Decimal

            porcentaje_administracion = Decimal(str(porcentaje_administracion or 0))
            porcentaje_imprevistos = Decimal(str(porcentaje_imprevistos or 0))
            porcentaje_utilidad = Decimal(str(porcentaje_utilidad or 0))

            # Verificar que al menos uno de los porcentajes sea mayor a cero
            if (
                porcentaje_administracion == 0
                and porcentaje_imprevistos == 0
                and porcentaje_utilidad == 0
            ):
                raise serializers.ValidationError(
                    {
                        "pactado_con_aiu": "Si el contrato está pactado con AIU, al menos uno de los porcentajes (administración, imprevistos o utilidad) debe ser mayor a cero."
                    }
                )

        return data

    def create(self, validated_data):
        """Crear nuevo contrato"""
        tercero_id = validated_data.pop("tercero_id")
        tercero = Tercero.objects.get(id=tercero_id)

        try:
            with transaction.atomic():
                contrato = TerceroContrato.objects.create(
                    tercero=tercero, **validated_data
                )
                return contrato
        except Exception as e:
            raise serializers.ValidationError(f"Error al crear contrato: {str(e)}")

    def update(self, instance, validated_data):
        """Actualizar contrato existente"""
        tercero_id = validated_data.pop("tercero_id", None)

        if tercero_id:
            tercero = Tercero.objects.get(id=tercero_id)
            validated_data["tercero"] = tercero

        try:
            with transaction.atomic():
                for attr, value in validated_data.items():
                    setattr(instance, attr, value)
                instance.save()
                return instance
        except Exception as e:
            raise serializers.ValidationError(f"Error al actualizar contrato: {str(e)}")


class TerceroContratoListSerializer(serializers.ModelSerializer):
    """Serializer para listar contratos con información básica"""

    tercero_nombre = serializers.CharField(
        source="tercero.nombre_persona_o_empresa", read_only=True
    )
    tercero_identificacion = serializers.CharField(
        source="tercero.identificacion", read_only=True
    )

    class Meta:
        model = TerceroContrato
        fields = [
            "id",
            "tercero_nombre",
            "tercero_identificacion",
            "contrato",
            "fecha",
            "descripcion",
            "activo",
            "pactado_con_aiu",
            "created_at",
        ]


class TerceroContratoDetailSerializer(serializers.ModelSerializer):
    """Serializer para mostrar detalles completos del contrato"""

    tercero_nombre = serializers.CharField(
        source="tercero.nombre_persona_o_empresa", read_only=True
    )
    tercero_identificacion = serializers.CharField(
        source="tercero.identificacion", read_only=True
    )
    tercero_nit = serializers.CharField(source="tercero.nit", read_only=True)

    class Meta:
        model = TerceroContrato
        fields = [
            "id",
            "tercero_nombre",
            "tercero_identificacion",
            "tercero_nit",
            "contrato",
            "fecha",
            "descripcion",
            "activo",
            "pactado_con_aiu",
            "porcentaje_administracion",
            "porcentaje_imprevistos",
            "porcentaje_utilidad",
            "observaciones",
            "created_at",
            "updated_at",
        ]
