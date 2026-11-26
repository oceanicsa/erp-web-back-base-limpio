"""
Serializers de certificados digitales para habilitación DIAN.

Contiene:
    - SubirCertificadoManualSerializer        (subida manual de .pfx/.p12)
    - SolicitudCertificadoCamerfirmaSerializer (solicitud automática vía RPA)
"""

from rest_framework import serializers

# ═══════════════════════════════════════════════════════════════════════════
# Subida manual de certificado (.pfx / .p12)
# ═══════════════════════════════════════════════════════════════════════════


class SubirCertificadoManualSerializer(serializers.Serializer):
    """
    Valida la subida de un certificado digital (.pfx / .p12).

    El archivo llega como multipart/form-data.
    Los metadatos se extraen en el frontend con node-forge.
    """

    MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB

    archivo = serializers.FileField(help_text="Archivo .pfx o .p12.")
    password = serializers.CharField(max_length=200)

    # Metadatos extraídos por el frontend (opcionales)
    subject = serializers.CharField(
        max_length=2000, required=False, default="", allow_blank=True
    )
    issuer = serializers.CharField(
        max_length=2000, required=False, default="", allow_blank=True
    )
    serial = serializers.CharField(
        max_length=100, required=False, default="", allow_blank=True
    )
    nit_certificado = serializers.CharField(
        max_length=50, required=False, default="", allow_blank=True
    )
    emitido_para = serializers.CharField(
        max_length=500, required=False, default="", allow_blank=True
    )
    emitido_por = serializers.CharField(
        max_length=500, required=False, default="", allow_blank=True
    )
    valido_desde = serializers.DateField(required=False, allow_null=True, default=None)
    valido_hasta = serializers.DateField(required=False, allow_null=True, default=None)
    tiene_clave_privada = serializers.BooleanField(required=False, default=False)

    # Credenciales Faclatam: solo obligatorias si no existen en ConfiguracionGeneral
    software_id = serializers.CharField(
        max_length=100,
        required=False,
        default="",
        allow_blank=True,
        help_text="ID del software Faclatam (si no está en configuración general).",
    )
    software_pin = serializers.CharField(
        max_length=50,
        required=False,
        default="",
        allow_blank=True,
        help_text="PIN del software Faclatam (si no está en configuración general).",
    )
    reconfigurar_faclatam = serializers.BooleanField(
        required=False,
        default=False,
        help_text=(
            "Si True, borra el token Faclatam de la empresa y vuelve a encolar "
            "empresa → software → certificado en orden."
        ),
    )
    omitir_faclatam = serializers.BooleanField(
        required=False,
        default=False,
        help_text=(
            "Si True, solo persiste el certificado en BD sin encolar setup Faclatam "
            "(ruta empresa nueva, paso 1 del wizard)."
        ),
    )

    def validate_archivo(self, value):
        nombre = value.name.lower()
        if not nombre.endswith((".pfx", ".p12")):
            raise serializers.ValidationError("Solo se permiten archivos .pfx o .p12.")
        if value.size > self.MAX_FILE_SIZE:
            raise serializers.ValidationError(
                "El archivo excede el tamaño máximo permitido (5 MB)."
            )
        return value


# ═══════════════════════════════════════════════════════════════════════════
# Solicitud automática vía Camerfirma (RPA)
# ═══════════════════════════════════════════════════════════════════════════


class SolicitudCertificadoCamerfirmaSerializer(serializers.Serializer):
    """
    Valida la solicitud de certificado digital a Camerfirma Colombia.
    Los datos se reenvían al microservicio RPA que llena el formulario web.
    """

    MAX_PDF_SIZE = 18 * 1024 * 1024  # 18 MB (límite de Camerfirma)

    # Datos personales
    nombre = serializers.CharField(max_length=100)
    apellido = serializers.CharField(max_length=100)
    cedula = serializers.CharField(max_length=20)
    email = serializers.EmailField()

    # Ubicación
    departamento = serializers.CharField(max_length=100)
    municipio = serializers.CharField(max_length=100)
    direccion = serializers.CharField(max_length=250)
    telefono = serializers.CharField(max_length=20)

    # Datos empresariales
    entidad = serializers.CharField(
        max_length=200, required=False, allow_blank=True, default=""
    )
    nit = serializers.CharField(
        max_length=20,
        required=False,
        allow_blank=True,
        default="",
        help_text="NIT de la empresa (persona jurídica).",
    )
    tipo_certificado = serializers.ChoiceField(
        choices=["Factura Electrónica", "Nómina Electrónica"],
        default="Factura Electrónica",
    )
    vigencia = serializers.ChoiceField(
        choices=["Un año", "Dos años"],
        default="Un año",
    )

    # Documentos adjuntos (PDF)
    cedula_pdf = serializers.FileField(required=False, allow_null=True)
    cedula_juridica_pdf = serializers.FileField(required=False, allow_null=True)
    rut_pdf = serializers.FileField(required=False, allow_null=True)
    existencia_legal_pdf = serializers.FileField(required=False, allow_null=True)

    def _validate_pdf(self, value, field_name):
        if value is None:
            return value
        nombre = value.name.lower()
        if not nombre.endswith(".pdf"):
            raise serializers.ValidationError(
                f"{field_name}: solo se permiten archivos PDF."
            )
        if value.size > self.MAX_PDF_SIZE:
            raise serializers.ValidationError(
                f"{field_name}: el archivo excede el tamaño máximo permitido (18 MB)."
            )
        return value

    def validate_cedula_pdf(self, value):
        return self._validate_pdf(value, "Cédula PDF")

    def validate_cedula_juridica_pdf(self, value):
        return self._validate_pdf(value, "Cédula jurídica PDF")

    def validate_rut_pdf(self, value):
        return self._validate_pdf(value, "RUT PDF")

    def validate_existencia_legal_pdf(self, value):
        return self._validate_pdf(value, "Existencia legal PDF")

    def validate_cedula(self, value):
        if not value.isdigit():
            raise serializers.ValidationError("La cédula solo debe contener números.")
        return value

    def validate_telefono(self, value):
        if not value.isdigit():
            raise serializers.ValidationError("El teléfono solo debe contener números.")
        return value

    def validate_nit(self, value):
        if value and not value.isdigit():
            raise serializers.ValidationError("El NIT solo debe contener números.")
        return value


# ═══════════════════════════════════════════════════════════════════════════
# Subida de certificado desde el RPA (automático vía monitoreo IMAP)
# ═══════════════════════════════════════════════════════════════════════════


class SubirCertificadoRPASerializer(SubirCertificadoManualSerializer):
    """
    Valida la subida de un certificado digital desde el microservicio RPA.

    Extiende el serializer manual con el NIT de la empresa destino,
    ya que el RPA no tiene usuario con empresa asignada.
    """

    nit_empresa = serializers.CharField(
        max_length=20,
        help_text="NIT de la empresa destino (para resolver la BD multi-tenant).",
    )

    def validate_nit_empresa(self, value):
        if not value.strip():
            raise serializers.ValidationError("El NIT de la empresa es requerido.")
        return value.strip()
