"""Serializers — generación de documentos a partir de otros."""

from decimal import Decimal

from rest_framework import serializers


class DocumentoGeneracionBuscarSerializer(serializers.Serializer):
    clase_destino = serializers.IntegerField()
    clase_origen = serializers.IntegerField()
    fecha_inicial = serializers.DateField()
    fecha_final = serializers.DateField()
    tercero_id = serializers.IntegerField(required=False, allow_null=True)
    prefijo = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    numero = serializers.IntegerField(required=False, allow_null=True)
    documento_destino_id = serializers.IntegerField(required=False, allow_null=True)
    page = serializers.IntegerField(required=False, default=1, min_value=1)
    page_size = serializers.IntegerField(
        required=False, default=50, min_value=1, max_value=200
    )

    def validate(self, attrs):
        if attrs["fecha_inicial"] > attrs["fecha_final"]:
            raise serializers.ValidationError(
                {
                    "fecha_inicial": (
                        "La fecha inicial no puede ser mayor a la fecha final."
                    ),
                    "fecha_final": (
                        "La fecha final no puede ser menor a la fecha inicial."
                    ),
                }
            )
        return attrs


class DocumentoGeneracionItemInputSerializer(serializers.Serializer):
    item_origen_id = serializers.IntegerField()
    cantidad_a_procesar = serializers.DecimalField(
        max_digits=20, decimal_places=6, min_value=Decimal("0.000001")
    )


class DocumentoGeneracionGenerarSerializer(serializers.Serializer):
    documento_origen_id = serializers.IntegerField()
    bodega_id = serializers.IntegerField()
    crear_nuevo = serializers.BooleanField(default=True)
    documento_destino_id = serializers.IntegerField(required=False, allow_null=True)
    tercero_destino_id = serializers.IntegerField(required=False, allow_null=True)
    tipo_documento_destino_id = serializers.IntegerField(
        required=False, allow_null=True
    )
    prefijo = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    fecha = serializers.DateField(required=False, allow_null=True)
    # Overrides de cabecera editados por el usuario en el flujo push.
    vendedor_destino_id = serializers.IntegerField(required=False, allow_null=True)
    forma_de_pago_destino_id = serializers.IntegerField(required=False, allow_null=True)
    observaciones = serializers.CharField(
        required=False, allow_blank=True, allow_null=True
    )
    items = DocumentoGeneracionItemInputSerializer(many=True, allow_empty=False)

    def validate(self, attrs):
        crear_nuevo = attrs.get("crear_nuevo", True)
        if not crear_nuevo and not attrs.get("documento_destino_id"):
            raise serializers.ValidationError(
                {"documento_destino_id": ("Obligatorio cuando crear_nuevo=false.")}
            )
        if crear_nuevo:
            if not attrs.get("tipo_documento_destino_id"):
                raise serializers.ValidationError(
                    {
                        "tipo_documento_destino_id": (
                            "Obligatorio al crear documento nuevo."
                        )
                    }
                )
            if not (attrs.get("prefijo") or "").strip():
                raise serializers.ValidationError(
                    {"prefijo": "Obligatorio al crear documento nuevo."}
                )
        ids = [it["item_origen_id"] for it in attrs.get("items") or []]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError(
                {
                    "items": (
                        "No se permiten item_origen_id duplicados; "
                        "consolide cantidades en una sola línea."
                    )
                }
            )
        return attrs
