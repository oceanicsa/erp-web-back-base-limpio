"""
Serializers de resoluciones de facturación DIAN.

Contiene:
    - ConsultarResolucionesSerializer  (modo automático vía RPA)
    - CrearResolucionSerializer        (crear nueva resolución vía RPA)
    - GuardarResolucionManualSerializer (modo manual)
"""

import re
import unicodedata

from rest_framework import serializers

RE_DOC_DIGITS = re.compile(r"^\d{4,12}$")
RE_FECHA_DIAN = re.compile(r"^\d{2}/\d{2}/\d{4}$")
TIPOS_SOLICITUD_RPA = frozenset(
    {"AUTORIZACION", "HABILITACION", "INHABILITACION"}
)


def _solo_digitos(valor: str) -> str:
    return re.sub(r"\D", "", (valor or "").strip())


def _validar_documento_dian(valor: str, etiqueta: str) -> str:
    digitos = _solo_digitos(valor)
    if not RE_DOC_DIGITS.fullmatch(digitos):
        raise serializers.ValidationError(
            f"{etiqueta} debe tener entre 4 y 12 dígitos (solo números)."
        )
    return digitos


def _normalizar_tipo_solicitud(valor: str | None) -> str | None:
    if not valor or not str(valor).strip():
        return None
    texto = str(valor).strip().upper()
    nfkd = unicodedata.normalize("NFKD", texto)
    sin_tildes = "".join(c for c in nfkd if not unicodedata.combining(c))
    if sin_tildes not in TIPOS_SOLICITUD_RPA:
        permitidos = ", ".join(sorted(TIPOS_SOLICITUD_RPA))
        raise serializers.ValidationError(
            f"tipo_solicitud debe ser uno de: {permitidos}."
        )
    return sin_tildes


def _normalizar_fecha_dian(valor: str | None, campo: str) -> str | None:
    if not valor or not str(valor).strip():
        return None
    texto = str(valor).strip()
    if RE_FECHA_DIAN.fullmatch(texto):
        return texto
    iso = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", texto)
    if iso:
        anio, mes, dia = iso.groups()
        return f"{dia}/{mes}/{anio}"
    raise serializers.ValidationError(
        f"{campo} debe estar en formato DD/MM/AAAA (ej. 10/10/2026)."
    )

# Tipos de facturación aceptados por el portal DIAN
TIPOS_FACTURACION_VALIDOS = [
    "FACTURA ELECTRONICA DE VENTA",
    "FACTURA DE TALONARIO O DE PAPEL",
    "DOCUMENTO SOPORTE",
    "POS ELECTRONICO",
]


class CamposRegistroFaclatamHabilitacionSerializer(serializers.Serializer):
    """Obligatorios: mismo criterio que inventario/resoluciones (Faclatam)."""

    tipo_documento_id = serializers.IntegerField()
    bodega_id = serializers.IntegerField()


class ConsultarResolucionesSerializer(CamposRegistroFaclatamHabilitacionSerializer):
    """Valida la entrada para consultar resoluciones vía RPA."""

    tipo_identificacion = serializers.CharField(
        max_length=20,
        default="13",
        help_text="Código del tipo de identificación del portal DIAN.",
    )
    nit_representante = serializers.CharField(
        max_length=20,
        help_text="NIT o cédula del representante legal.",
    )
    nit_empresa = serializers.CharField(
        max_length=20,
        required=False,
        default="",
        allow_blank=True,
        help_text="NIT de la empresa (requerido para login a nombre de un tercero).",
    )
    password = serializers.CharField(
        max_length=200,
        help_text="Contraseña del portal MUISCA.",
    )
    modo_login = serializers.ChoiceField(
        choices=["tercero", "propio"],
        default="tercero",
        help_text="Modo de login: 'tercero' o 'propio'.",
    )
    tipo_solicitud = serializers.CharField(
        max_length=50,
        required=False,
        allow_null=True,
        allow_blank=True,
        default=None,
        help_text="Filtro: tipo de solicitud (HABILITACION, AUTORIZACION, INHABILITACION).",
    )
    fecha_desde = serializers.CharField(
        max_length=10,
        required=False,
        allow_null=True,
        allow_blank=True,
        default=None,
        help_text="Filtro: fecha desde (DD/MM/AAAA).",
    )
    fecha_hasta = serializers.CharField(
        max_length=10,
        required=False,
        allow_null=True,
        allow_blank=True,
        default=None,
        help_text="Filtro: fecha hasta (DD/MM/AAAA).",
    )

    def validate_nit_representante(self, value):
        return _validar_documento_dian(value, "El documento del representante")

    def validate_nit_empresa(self, value):
        if not value or not str(value).strip():
            return ""
        return _validar_documento_dian(value, "El NIT de la empresa")

    def validate_tipo_solicitud(self, value):
        return _normalizar_tipo_solicitud(value)

    def validate_fecha_desde(self, value):
        return _normalizar_fecha_dian(value, "fecha_desde")

    def validate_fecha_hasta(self, value):
        return _normalizar_fecha_dian(value, "fecha_hasta")

    def validate(self, attrs):
        if (
            attrs.get("modo_login") == "tercero"
            and not attrs.get("nit_empresa", "").strip()
        ):
            raise serializers.ValidationError(
                {
                    "nit_empresa": "El NIT de la empresa es requerido para login a nombre de un tercero."
                }
            )
        return attrs


class CrearResolucionSerializer(CamposRegistroFaclatamHabilitacionSerializer):
    """Valida la entrada para crear una nueva resolución vía RPA."""

    tipo_identificacion = serializers.CharField(
        max_length=20,
        default="13",
        help_text="Código del tipo de identificación del portal DIAN.",
    )
    nit_representante = serializers.CharField(
        max_length=20,
        help_text="NIT o cédula del representante legal.",
    )
    nit_empresa = serializers.CharField(
        max_length=20,
        required=False,
        default="",
        allow_blank=True,
        help_text="NIT de la empresa (requerido para login a nombre de un tercero).",
    )
    password = serializers.CharField(
        max_length=200,
        help_text="Contraseña del portal MUISCA.",
    )
    modo_login = serializers.ChoiceField(
        choices=["tercero", "propio"],
        default="tercero",
        help_text="Modo de login: 'tercero' o 'propio'.",
    )
    prefijo = serializers.CharField(
        max_length=4,
        help_text="Prefijo de facturación (máx 4 caracteres alfanuméricos, inicia con letra).",
    )
    tipo_facturacion = serializers.ChoiceField(
        choices=[
            ("FACTURA ELECTRONICA DE VENTA", "Factura electrónica de venta"),
            ("FACTURA DE TALONARIO O DE PAPEL", "Factura de talonario o de papel"),
            ("DOCUMENTO SOPORTE", "Documento soporte"),
            ("POS ELECTRONICO", "POS electrónico"),
        ],
        help_text="Tipo de facturación.",
    )
    rango_desde = serializers.IntegerField(
        min_value=1,
        help_text="Número inicial del rango de facturación.",
    )
    rango_hasta = serializers.IntegerField(
        min_value=1,
        help_text="Número final del rango de facturación.",
    )

    def validate_nit_representante(self, value):
        return _validar_documento_dian(value, "El documento del representante")

    def validate_nit_empresa(self, value):
        if not value or not str(value).strip():
            return ""
        return _validar_documento_dian(value, "El NIT de la empresa")

    def validate_prefijo(self, value):
        value = value.strip().upper()
        if not re.match(r"^[A-Z][A-Z0-9]{0,3}$", value):
            raise serializers.ValidationError(
                "El prefijo debe iniciar con una letra, contener solo letras y números, "
                "y tener máximo 4 caracteres."
            )
        return value

    def validate(self, attrs):
        if (
            attrs.get("modo_login") == "tercero"
            and not attrs.get("nit_empresa", "").strip()
        ):
            raise serializers.ValidationError(
                {
                    "nit_empresa": "El NIT de la empresa es requerido para login a nombre de un tercero."
                }
            )
        if attrs["rango_hasta"] < attrs["rango_desde"]:
            raise serializers.ValidationError(
                {
                    "rango_hasta": "El número final no puede ser menor que el número inicial."
                }
            )
        return attrs


class GuardarResolucionManualSerializer(CamposRegistroFaclatamHabilitacionSerializer):
    """Valida los datos de una resolución ingresada manualmente."""

    numero_resolucion = serializers.CharField(max_length=20)
    prefijo = serializers.CharField(max_length=5)
    numero_inicial = serializers.IntegerField(min_value=0)
    numero_final = serializers.IntegerField(min_value=0)
    fecha_expedicion = serializers.DateField()
    vigencia_meses = serializers.IntegerField(required=False, default=0, min_value=0)
    clave_tecnica = serializers.CharField(
        max_length=250,
        required=False,
        default="",
        allow_blank=True,
    )
    fecha_hasta = serializers.DateField(required=False, allow_null=True, default=None)

    def validate(self, attrs):
        if attrs["numero_final"] < attrs["numero_inicial"]:
            raise serializers.ValidationError(
                {
                    "numero_final": "El número final no puede ser menor que el número inicial."
                }
            )
        return attrs
