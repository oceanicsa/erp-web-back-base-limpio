"""Serializers — grupos producto / retenciones / cuentas contables.

La forma de escritura se valida aquí; las reglas de negocio viven en el servicio.
La lectura API se serializa en el modelo (``serializar_grupo`` / ``serializar_grupo_producto_api``).
"""

from rest_framework import serializers


class GrupoProductoRetencionWriteSerializer(serializers.Serializer):
    grupo_producto = serializers.IntegerField()
    concepto_retencion = serializers.IntegerField(required=False, allow_null=True)
    cuenta_retefuente_declarante = serializers.IntegerField(
        required=False, allow_null=True
    )
    cuenta_retefuente_no_declarante = serializers.IntegerField(
        required=False, allow_null=True
    )
    cuenta_reteica_declarante = serializers.IntegerField(
        required=False, allow_null=True
    )
    cuenta_reteica_no_declarante = serializers.IntegerField(
        required=False, allow_null=True
    )


class TipoInventarioRetencionCuentaContableWriteSerializer(serializers.Serializer):
    """Contrato de escritura. ``requiere_clase`` en context (create=True)."""

    clase_documento = serializers.IntegerField(required=False, allow_null=True)
    grupos_producto = GrupoProductoRetencionWriteSerializer(
        many=True, allow_empty=False
    )

    def validate(self, attrs):
        if self.context.get("requiere_clase") and attrs.get("clase_documento") in (
            None,
            "",
        ):
            raise serializers.ValidationError(
                {"clase_documento": "Este campo es obligatorio."}
            )
        return attrs


class GrupoProductoRetencionSerializer(serializers.Serializer):
    """Esquema documental de fila grupo (la respuesta real la arma el modelo)."""

    grupo_producto = serializers.IntegerField()
    grupo_producto_desc = serializers.CharField()
    concepto_retencion = serializers.IntegerField(allow_null=True)
    concepto_retencion_desc = serializers.CharField(allow_blank=True)
    concepto_retencion_anio = serializers.IntegerField(allow_null=True)
    pct_declarante = serializers.CharField(allow_null=True, required=False)
    pct_no_declarante = serializers.CharField(allow_null=True, required=False)
    valor_base_uvt = serializers.CharField(allow_null=True, required=False)
    cuenta_retefuente_declarante = serializers.IntegerField(allow_null=True)
    cuenta_retefuente_declarante_cod = serializers.CharField(allow_blank=True)
    cuenta_retefuente_declarante_desc = serializers.CharField(allow_blank=True)
    cuenta_retefuente_no_declarante = serializers.IntegerField(allow_null=True)
    cuenta_retefuente_no_declarante_cod = serializers.CharField(allow_blank=True)
    cuenta_retefuente_no_declarante_desc = serializers.CharField(allow_blank=True)
    cuenta_reteica_declarante = serializers.IntegerField(allow_null=True)
    cuenta_reteica_declarante_cod = serializers.CharField(allow_blank=True)
    cuenta_reteica_declarante_desc = serializers.CharField(allow_blank=True)
    cuenta_reteica_no_declarante = serializers.IntegerField(allow_null=True)
    cuenta_reteica_no_declarante_cod = serializers.CharField(allow_blank=True)
    cuenta_reteica_no_declarante_desc = serializers.CharField(allow_blank=True)


class TipoInventarioRetencionCuentaContableSerializer(serializers.Serializer):
    """Esquema documental del grupo por clase (respuesta = dict del servicio/modelo)."""

    id = serializers.IntegerField()
    clase_documento = serializers.IntegerField()
    clase_documento_desc = serializers.CharField()
    grupos_producto = GrupoProductoRetencionSerializer(many=True)
    created_at = serializers.DateTimeField(allow_null=True)
    updated_at = serializers.DateTimeField(allow_null=True)
