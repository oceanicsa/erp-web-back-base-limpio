from rest_framework import serializers

from ewoa.core.api.serializers import BaseDisplaySerializer
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_documento import (
    ModoInterfazContabilidadChoices,
    ModoInterfazCxcChoices,
    ModoInterfazCxpChoices,
    NaturalezaChoices,
    TipoDocumento,
    TipoDocumentoConfiguracion,
    TipoDocumentoConsecutivo,
)
from ewoa.inventory.serializers.bodega import BodegaDisplaySerializer


class TipoDocumentoSerializer(serializers.ModelSerializer):
    """Serializer para entrada de datos (create/update)

    El campo `codigo` se marca como opcional y se permite vacío porque el
    service `TipoDocumentoService._asignar_codigo_si_no_existe` lo genera
    automáticamente cuando no se proporciona en la creación. En la
    actualización, el service descarta el valor vacío para preservar el
    código existente.
    """

    codigo = serializers.SlugField(
        max_length=20,
        required=False,
        allow_blank=True,
    )

    class Meta:
        model = TipoDocumento
        fields = "__all__"


class TipoDocumentoReadSerializer(serializers.ModelSerializer):
    """Serializer para respuesta (read) - incluye naturaleza_descripcion y clase_documento_descripcion"""

    naturaleza_descripcion = serializers.SerializerMethodField(read_only=True)
    clase_documento_descripcion = serializers.SerializerMethodField(read_only=True)
    modo_interfaz_cxc_descripcion = serializers.SerializerMethodField(read_only=True)
    modo_interfaz_cxp_descripcion = serializers.SerializerMethodField(read_only=True)
    modo_interfaz_contabilidad_descripcion = serializers.SerializerMethodField(
        read_only=True
    )
    valores_predeterminados = serializers.SerializerMethodField(read_only=True)

    def get_naturaleza_descripcion(self, obj):
        """Obtener la descripción de la naturaleza"""
        if obj.naturaleza is None:
            return None
        return NaturalezaChoices(obj.naturaleza).label

    def get_clase_documento_descripcion(self, obj):
        """Obtener la descripción de la clase de documento"""
        if obj.clase_documento is None:
            return None
        return TipoDocumentoConstants.get_clase_documento_display(obj.clase_documento)

    def get_modo_interfaz_cxc_descripcion(self, obj):
        if obj.modo_interfaz_cxc is None:
            return None
        return ModoInterfazCxcChoices(obj.modo_interfaz_cxc).label

    def get_modo_interfaz_cxp_descripcion(self, obj):
        if obj.modo_interfaz_cxp is None:
            return None
        return ModoInterfazCxpChoices(obj.modo_interfaz_cxp).label

    def get_modo_interfaz_contabilidad_descripcion(self, obj):
        if obj.modo_interfaz_contabilidad is None:
            return None
        return ModoInterfazContabilidadChoices(obj.modo_interfaz_contabilidad).label

    def get_valores_predeterminados(self, obj):
        """Retorna IDs de tercero/vendedor/forma de pago predeterminados si existen"""
        try:
            vp = obj.valores_predeterminados
        except Exception:
            return None
        return {
            "tercero_id": vp.tercero_id,
            "vendedor_id": vp.vendedor_id,
            "forma_de_pago": vp.forma_de_pago_id,
            "forma_de_pago_id": vp.forma_de_pago_id,
        }

    class Meta:
        model = TipoDocumento
        fields = "__all__"


class TipoDocumentoDisplaySerializer(BaseDisplaySerializer):

    class Meta(BaseDisplaySerializer.Meta):
        model = TipoDocumento


class TipoDocumentoDocumentoDisplaySerializer(BaseDisplaySerializer):
    class Meta:
        model = TipoDocumento
        fields = (
            "value",
            "display_name",
            "activo",
        )

    def get_value(self, obj):
        return obj.id

    def get_display_name(self, obj):
        return f"{obj.codigo} - {obj.descripcion} ({obj.get_naturaleza_display()})"


class TipoDocumentoConsecutivoSerializer(serializers.ModelSerializer):
    """Serializer para entrada de datos (create/update)"""

    class Meta:
        model = TipoDocumentoConsecutivo
        fields = "__all__"


class TipoDocumentoConsecutivoReadSerializer(serializers.ModelSerializer):
    """Serializer para respuesta (read)"""

    tipo_documento = TipoDocumentoDisplaySerializer()
    bodega = BodegaDisplaySerializer()

    class Meta:
        model = TipoDocumentoConsecutivo
        fields = "__all__"


class TipoDocumentoConfiguracionSerializer(serializers.ModelSerializer):
    """Serializer para entrada de datos (create/update)"""

    class Meta:
        model = TipoDocumentoConfiguracion
        fields = "__all__"
