from rest_framework import serializers

from ewoa.agenda.models import Cita


class CitaSerializer(serializers.ModelSerializer):
    producto_descripcion = serializers.CharField(
        source="producto.descripcion", read_only=True
    )
    precio_unitario = serializers.SerializerMethodField()
    cliente_nombre = serializers.SerializerMethodField()

    class Meta:
        model = Cita
        fields = (
            "id",
            "codigo",
            "bodega_id",
            "vendedor_id",
            "producto_id",
            "producto_descripcion",
            "precio_unitario",
            "tercero_id",
            "cliente_nombre",
            "documento_identidad",
            "celular",
            "nota",
            "inicio",
            "fin",
            "estado",
            "documento_id",
            "origen",
            "confirmacion_enviada_at",
            "recordatorio_enviado_at",
        )

    def get_precio_unitario(self, obj: Cita):
        if not obj.producto_id:
            return None
        producto = obj.producto
        if producto is None:
            return None
        return producto.precio_venta_export

    def get_cliente_nombre(self, obj: Cita) -> str:
        tercero = getattr(obj, "tercero", None)
        if tercero is not None:
            nombre = (getattr(tercero, "descripcion", None) or "").strip()
            if nombre:
                return nombre
        return ""


class CrearCitaSerializer(serializers.Serializer):  # pylint: disable=abstract-method
    tipo_identificacion_id = serializers.IntegerField()
    documento_identidad = serializers.CharField(max_length=50)
    nombre = serializers.CharField(max_length=120, required=False, allow_blank=True)
    apellido = serializers.CharField(max_length=120, required=False, allow_blank=True)
    primer_nombre = serializers.CharField(
        max_length=120, required=False, allow_blank=True
    )
    correo = serializers.EmailField(max_length=254)
    celular = serializers.CharField(max_length=50)
    ciudad_id = serializers.IntegerField()
    producto_id = serializers.IntegerField()
    bodega_id = serializers.IntegerField(required=False, allow_null=True)
    sede_id = serializers.IntegerField(required=False, write_only=True)
    vendedor_id = serializers.IntegerField(required=False, allow_null=True)
    inicio = serializers.DateTimeField()
    nota = serializers.CharField(required=False, allow_blank=True, default="")
    direccion = serializers.CharField(required=False, allow_blank=True, default="")
    telefono_fijo = serializers.CharField(required=False, allow_blank=True, default="")
    fecha_nacimiento = serializers.DateField(required=False, allow_null=True)
    observacion_pedido = serializers.CharField(
        required=False, allow_blank=True, default=""
    )

    def validate(self, attrs):
        bodega_id = attrs.get("bodega_id")
        sede_id = attrs.get("sede_id")
        if bodega_id is None and sede_id is not None:
            attrs["bodega_id"] = sede_id
        elif bodega_id is None and sede_id is None:
            raise serializers.ValidationError(
                {"bodega_id": "Indique bodega_id o sede_id (alias)."},
            )
        attrs.pop("sede_id", None)
        nombre = (attrs.get("nombre") or "").strip()
        primer = (attrs.get("primer_nombre") or "").strip()
        if not nombre and not primer:
            raise serializers.ValidationError(
                {"nombre": "Indique al menos el nombre del cliente"},
            )
        return attrs


class ReprogramarCitaSerializer(
    serializers.Serializer
):  # pylint: disable=abstract-method
    inicio = serializers.DateTimeField()
    vendedor_id = serializers.IntegerField(required=False, allow_null=True)
    gestion_token = serializers.CharField(required=False, allow_blank=True)
