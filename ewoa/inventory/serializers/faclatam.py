"""Serializers para Faclatam"""

from rest_framework import serializers

from ewoa.inventory.models.faclatam import FaclatamPeticion


class FaclatamEnviarSerializer(serializers.Serializer):
    """Serializer para enviar petición a Faclatam"""

    documento_id = serializers.IntegerField(required=True)
    payload = serializers.DictField(required=True)
    endpoint = serializers.CharField(
        required=False,
        allow_blank=True,
        help_text="Sufijo del endpoint API (ej. invoice, numbering-range). Se combina con /api/ubl2.1/",
    )
    method = serializers.ChoiceField(
        choices=["GET", "POST", "PUT", "PATCH", "DELETE"],
        required=False,
        default="POST",
        help_text="Método HTTP para la llamada a la API de Faclatam (default POST).",
    )

    def validate_documento_id(self, value):
        """Valida que el documento existe"""
        from ewoa.inventory.models.documentos import Documento

        if not Documento.objects.filter(id=value).exists():
            raise serializers.ValidationError("El documento no existe")
        return value


class FaclatamEnviarPruebaMasivaSerializer(serializers.Serializer):
    """Serializer para encolar N peticiones de prueba (mini servicio / colas)."""

    cantidad = serializers.IntegerField(required=True, min_value=1, max_value=50)
    documento_id = serializers.IntegerField(required=False, default=1)
    reset_delay = serializers.BooleanField(required=False, default=False)

    def validate_documento_id(self, value):
        from ewoa.inventory.models.documentos import Documento

        if not Documento.objects.filter(id=value).exists():
            raise serializers.ValidationError("El documento no existe")
        return value


class ConfigurarEmpresaFaclatamSerializer(serializers.Serializer):
    """
    Parámetros para configurar empresa en Faclatam (Anexo 1).
    Puedes mandar todos los datos en el body (no hace falta que el usuario tenga empresa).
    Si envías todo en el body, se usa tal cual. Si no, se rellena desde la empresa del usuario.
    company_id (opcional): si quieres enviar la petición a la cola para una empresa concreta
    aunque tu usuario no tenga empresa asignada, pásalo aquí (ID de SuscriptorEmpresa).
    """

    company_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        help_text="Opcional. ID de la empresa (SuscriptorEmpresa) para crear la petición y enviar a cola. Si no se envía, se usa la empresa del usuario (si tiene).",
    )
    type_document_identification_id = serializers.CharField(
        required=False,
        allow_blank=True,
        help_text="Tipo de identificación tributaria (NIT, cédula, etc.).",
    )
    type_organization_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=1,
        max_value=2,
        help_text="1=Persona Jurídica y asimiladas, 2=Persona Natural y asimiladas.",
    )
    type_regime_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=1,
        max_value=2,
        help_text="1=Responsable de IVA, 2=No Responsable de IVA.",
    )
    type_liability_id = serializers.CharField(
        required=False,
        allow_blank=True,
        help_text="Ej: O-13 (Gran contribuyente), O-15, O-23, O-47, R-99-PN (No aplica).",
    )
    business_name = serializers.CharField(
        required=False,
        allow_blank=True,
        help_text="Razón social (nombre de la empresa).",
    )
    merchant_registration = serializers.CharField(
        required=False,
        allow_blank=True,
        default="0000000-00",
        help_text="Registro mercantil (por defecto 0000000-00).",
    )
    municipality_id = serializers.IntegerField(
        required=False, allow_null=True, help_text="ID del municipio."
    )
    address = serializers.CharField(required=False, allow_blank=True)
    phone = serializers.CharField(required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)


TIPO_CONFIG_SOFTWARE_FACTURA = "factura"
TIPO_CONFIG_SOFTWARE_EQDOCS = "eqdocs"
TIPO_CONFIG_SOFTWARE_SOPORTE = "soporte"


class ConfigurarSoftwareFaclatamSerializer(serializers.Serializer):
    """
    Parámetros para configurar software en Faclatam (Factura venta, Doc. Equivalente POS, Doc. Soporte).
    Envía a cola con id y pin quemados. company_id opcional (por defecto empresa del usuario).
    """

    company_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        help_text="Opcional. ID de la empresa (SuscriptorEmpresa). Si no se envía, se usa la empresa del usuario.",
    )
    tipo = serializers.ChoiceField(
        choices=[
            (TIPO_CONFIG_SOFTWARE_FACTURA, "Factura de venta (config/software)"),
            (
                TIPO_CONFIG_SOFTWARE_EQDOCS,
                "Documento Equivalente POS (config/softwareeqdocs)",
            ),
            (
                TIPO_CONFIG_SOFTWARE_SOPORTE,
                "Documento Soporte (config/softwaresupportdocument)",
            ),
        ],
        default=TIPO_CONFIG_SOFTWARE_FACTURA,
        help_text="Tipo de configuración de software.",
    )
    software_id = serializers.CharField(required=True, help_text="ID del software.")
    software_pin = serializers.CharField(required=True, help_text="PIN del software.")


class ConfigurarEnvironmentFaclatamSerializer(serializers.Serializer):
    """
    Parámetros para config/environment en Faclatam (método PUT).
    Solo se envía type_environment_id al payload (obligatorio).
    """

    type_environment_id = serializers.IntegerField(
        default=1,
        help_text="ID del tipo de ambiente (ej. 1 = producción). Se envía en el payload a config/environment.",
    )
    company_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        help_text="Opcional. ID de la empresa. Si no se envía, se usa la empresa del usuario.",
    )


class FaclatamEstadoSerializer(serializers.ModelSerializer):
    """Serializer para consultar estado de petición"""

    class Meta:
        model = FaclatamPeticion
        fields = [
            "id",
            "documento_id",
            "estado",
            "intentos",
            "max_intentos",
            "respuesta",
            "error_mensaje",
            "created_at",
            "updated_at",
            "procesado_at",
        ]
        read_only_fields = fields


class ConsultarDatosTerceroSerializer(serializers.Serializer):
    """Serializer para consultar datos de tercero desde Faclatam"""

    nit = serializers.CharField(
        required=True,
        max_length=20,
        help_text="Número de identificación del tercero",
    )
    tipo_documento_id = serializers.IntegerField(
        required=True,
        help_text="ID del tipo de documento de identificación",
    )

    def validate_tipo_documento_id(self, value):
        """Valida que el tipo de documento existe"""
        from ewoa.common.models.tercero import TipoDeIdentificacion

        if not TipoDeIdentificacion.objects.filter(id=value).exists():
            raise serializers.ValidationError("El tipo de documento no existe")
        return value
