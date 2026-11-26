"""
Serializers — documentos contables.
"""

from rest_framework import serializers

from ewoa.contabilidad.models.documento_ct import DocumentoCt


class DocumentoCtCreateSerializer(serializers.Serializer):
    """
    Entrada POST; validación de reglas en DocumentoCtService.
    """

    tipo_comprobante = serializers.IntegerField(required=False, allow_null=True)
    prefijo = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=5
    )
    numero_documento = serializers.IntegerField(
        required=False, allow_null=True, min_value=0
    )
    anio = serializers.IntegerField(required=False, allow_null=True)
    mes = serializers.IntegerField(required=False, allow_null=True)
    dia = serializers.IntegerField(required=False, allow_null=True)
    tercero = serializers.IntegerField(required=False, allow_null=True)
    documento_externo = serializers.CharField(
        required=False, allow_blank=True, max_length=50
    )
    observaciones = serializers.CharField(required=False, allow_blank=True)


class DocumentoCtUpdateSerializer(serializers.Serializer):
    """
    Entrada PUT; validación de reglas en DocumentoCtService.
    """

    prefijo = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=5
    )
    numero_documento = serializers.IntegerField(
        required=False, allow_null=True, min_value=0
    )
    anio = serializers.IntegerField(required=False, allow_null=True)
    mes = serializers.IntegerField(required=False, allow_null=True)
    dia = serializers.IntegerField(required=False, allow_null=True)
    tercero = serializers.IntegerField(required=False, allow_null=True)
    documento_externo = serializers.CharField(
        required=False, allow_blank=True, max_length=50
    )
    observaciones = serializers.CharField(required=False, allow_blank=True)


class DocumentoCtSerializer(serializers.ModelSerializer):
    tipo_de_documento_desc = serializers.CharField(
        source="tipo_comprobante.descripcion",
        read_only=True,
    )
    tercero_nit = serializers.SerializerMethodField()
    tercero_desc = serializers.SerializerMethodField()
    estado_edicion_desc = serializers.SerializerMethodField()
    usuario_desc = serializers.SerializerMethodField()
    esta_descuadrado = serializers.SerializerMethodField()
    asiento_ajustado_por_desc = serializers.SerializerMethodField()

    class Meta:
        model = DocumentoCt
        fields = [
            "id",
            "tipo_comprobante",
            "tipo_de_documento_desc",
            "documento_inv_origen",
            "prefijo",
            "numero_documento",
            "anio",
            "mes",
            "dia",
            "fecha_texto",
            "documento_externo",
            "tercero",
            "tercero_nit",
            "tercero_desc",
            "estado_edicion",
            "estado_edicion_desc",
            "anulado",
            "total_debitos",
            "total_creditos",
            "esta_descuadrado",
            "observaciones",
            "asiento_ajustado_manual",
            "asiento_ajustado_en",
            "asiento_ajustado_por",
            "asiento_ajustado_por_desc",
            "usuario_desc",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_tercero_nit(self, obj: DocumentoCt):
        if obj.tercero_id is None:
            return None
        return obj.tercero.identificacion

    def get_tercero_desc(self, obj: DocumentoCt):
        if obj.tercero_id is None:
            return None
        return obj.tercero.descripcion

    def get_estado_edicion_desc(self, obj: DocumentoCt) -> str:
        return obj.get_estado_edicion_display().lower()

    def get_usuario_desc(self, obj: DocumentoCt):
        if obj.usuario_id is None:
            return None
        return obj.usuario.username

    def get_esta_descuadrado(self, obj: DocumentoCt) -> bool:
        return obj.esta_descuadrado()

    def get_asiento_ajustado_por_desc(self, obj: DocumentoCt):
        if obj.asiento_ajustado_por_id is None:
            return None
        user = obj.asiento_ajustado_por
        return getattr(user, "username_sin_prefijo", user.username)
