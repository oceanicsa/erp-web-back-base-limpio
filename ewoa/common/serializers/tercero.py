from django.core.exceptions import ValidationError
from django.db import DataError, IntegrityError, transaction
from rest_framework import serializers


class TerceroError(Exception):
    """Excepción personalizada para errores de tercero"""

    def __init__(self, message, error, field, code, raw_error=None):
        self.message = message
        self.error = error
        self.field = field
        self.code = code
        self.raw_error = raw_error  # Mensaje real de BD para depuración
        super().__init__(self.message)


def _alias_bd_actual() -> str:
    """BD del tenant actual (router); default si no hay contexto."""
    from ewoa.core.middleware import get_current_db_name

    return get_current_db_name() or "default"


def _acumular_email_tercero(
    emails_por_clave: dict[str, dict],
    correo: str | None,
    *,
    envio_informes: bool = False,
    envio_factura_electronica: bool = False,
    notificacion_resolucion: bool = False,
    notificacion_certificado_digital: bool = False,
    notificacion_folio: bool = False,
    notificacion_cartera: bool = False,
) -> None:
    """Une flags del mismo correo (email / emailFe / lista correos) en una sola fila."""
    texto = (correo or "").strip()
    clave = texto.lower()
    if not clave:
        return
    actual = emails_por_clave.get(clave)
    if actual is None:
        emails_por_clave[clave] = {
            "email": texto,
            "envio_informes": bool(envio_informes),
            "envio_factura_electronica": bool(envio_factura_electronica),
            "notificacion_resolucion": bool(notificacion_resolucion),
            "notificacion_certificado_digital": bool(notificacion_certificado_digital),
            "notificacion_folio": bool(notificacion_folio),
            "notificacion_cartera": bool(notificacion_cartera),
        }
        return
    if envio_informes:
        actual["envio_informes"] = True
    if envio_factura_electronica:
        actual["envio_factura_electronica"] = True
    if notificacion_resolucion:
        actual["notificacion_resolucion"] = True
    if notificacion_certificado_digital:
        actual["notificacion_certificado_digital"] = True
    if notificacion_folio:
        actual["notificacion_folio"] = True
    if notificacion_cartera:
        actual["notificacion_cartera"] = True


from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.models.tercero import (
    ActividadEconomica,
    Ciudad,
    DianResponsabilidad,
    DianTipoDeImpuesto,
    Etiqueta,
    NomenclaturaDireccionesDian,
    Tercero,
    TerceroDato,
    TerceroDireccionDespacho,
    TerceroEmail,
    TerceroOperadorCrediticio,
    TerceroResponsabilidadDian,
    TerceroTelefono,
    TerceroTipoDeImpuestoDian,
    TipoDeIdentificacion,
    TipoTercero,
)
from ewoa.common.models.vendedor import Vendedores
from ewoa.core.api.serializers import BaseDisplaySerializer
from ewoa.inventory.models.forma_pago import FormaDePago


class TerceroErrorHandler:
    """Manejador de errores para terceros con mensajes user-friendly"""

    ERROR_MESSAGES = {
        "permission_denied": {
            "message": "No tiene permiso",
            "detail": "No tiene permisos suficientes para realizar esta acción.",
            "field": "general",
            "code": "TER_001",
        },
        "tercero_existente": {
            "message": "Tercero existente",
            "detail": "Ya existe un tercero con esta información. Por favor, verifique los datos.",
            "field": "nit",
            "code": "TER_002",
        },
        "tercero_no_existe": {
            "message": "Tercero no existe",
            "detail": "El tercero especificado no existe en el sistema.",
            "field": "general",
            "code": "TER_003",
        },
        "dato_requerido": {
            "message": "Dato requerido",
            "detail": "Faltan datos obligatorios. Por favor, complete todos los campos requeridos.",
            "field": "general",
            "code": "TER_004",
        },
        "tercero_en_uso": {
            "message": "Tercero en uso",
            "detail": "No se puede eliminar el tercero porque está siendo utilizado en otras operaciones.",
            "field": "general",
            "code": "TER_005",
        },
        "datos_no_validos": {
            "message": "Datos no válidos",
            "detail": "Los datos enviados no son válidos. Por favor, verifique la información.",
            "field": "general",
            "code": "TER_006",
        },
        "identificacion_duplicate": {
            "message": "Ya existe un tercero con este NIT o identificación",
            "detail": "El número de identificación (NIT) que está intentando registrar ya pertenece a otro tercero en esta empresa. Use otro número o busque el tercero existente.",
            "field": "nit",
            "code": "TER_002",
        },
        "email_duplicate": {
            "message": "Ya existe un tercero con este correo electrónico",
            "detail": "El correo electrónico ya está registrado en otro tercero. Use un correo diferente o busque el tercero existente.",
            "field": "email",
            "code": "TER_002",
        },
        "telefono_duplicate": {
            "message": "Ya existe un tercero con este teléfono",
            "detail": "El número de teléfono ya está registrado en otro tercero. Use otro número o busque el tercero existente.",
            "field": "telefono",
            "code": "TER_002",
        },
        "foreign_key_invalid": {
            "message": "Datos no válidos",
            "detail": "Uno de los campos de referencia no existe. Por favor, verifique los datos seleccionados.",
            "field": "general",
            "code": "TER_006",
        },
        "validation_error": {
            "message": "Datos no válidos",
            "detail": "Los datos enviados no son válidos. Por favor, verifique la información.",
            "field": "general",
            "code": "TER_006",
        },
        # Códigos para Tercero: Datos predeterminados
        "tercero_datos_predeterminados_permission_denied": {
            "message": "No tiene permiso",
            "detail": "No tiene permisos suficientes para realizar esta acción.",
            "field": "general",
            "code": "TERDATPRE_001",
        },
    }

    @classmethod
    def handle_integrity_error(cls, error):
        """Maneja errores de integridad de base de datos"""
        error_message = str(error)

        if "identificacion" in error_message and "unique constraint" in error_message:
            return cls.ERROR_MESSAGES["identificacion_duplicate"]
        elif "email" in error_message and "unique constraint" in error_message:
            return cls.ERROR_MESSAGES["email_duplicate"]
        elif "telefono" in error_message and "unique constraint" in error_message:
            return cls.ERROR_MESSAGES["telefono_duplicate"]
        else:
            return {
                "message": "Dato duplicado: ya existe un tercero con esta información",
                "detail": "Un dato que debe ser único (NIT, correo o teléfono) ya está registrado en otro tercero. Verifique el NIT, correo electrónico y teléfono e intente de nuevo.",
                "field": "general",
                "code": "TER_006",
            }

    @classmethod
    def handle_validation_error(cls, error):
        """Maneja errores de validación"""
        return cls.ERROR_MESSAGES["validation_error"]

    @classmethod
    def handle_permission_error(cls):
        """Maneja errores de permisos"""
        return cls.ERROR_MESSAGES["permission_denied"]

    @classmethod
    def handle_tercero_not_found(cls):
        """Maneja cuando no se encuentra un tercero"""
        return cls.ERROR_MESSAGES["tercero_no_existe"]

    @classmethod
    def handle_tercero_in_use(cls):
        """Maneja cuando un tercero está en uso"""
        return cls.ERROR_MESSAGES["tercero_en_uso"]

    @classmethod
    def handle_required_field_error(cls, field_name):
        """Maneja errores de campos requeridos"""
        error_data = cls.ERROR_MESSAGES["dato_requerido"].copy()
        error_data["field"] = field_name
        return error_data

    @classmethod
    def format_error_response(cls, error_type, error_data):
        """Formatea la respuesta de error para el frontend"""
        return {
            "message": error_data["message"],
            "error": error_data["detail"],
            "errors": {
                error_data["field"]: [
                    {
                        "code": error_data["code"],
                        "message": error_data["detail"],
                        "field": error_data["field"],
                    }
                ]
            },
        }

    @classmethod
    def create_simple_error(cls, error_data):
        """Crea un error simple para el frontend"""
        return {
            "message": error_data["message"],
            "error": error_data["detail"],
            "field": error_data["field"],
            "code": error_data["code"],
        }


class TipoIdentificacionDisplaySerializer(BaseDisplaySerializer):

    class Meta(BaseDisplaySerializer.Meta):
        model = TipoDeIdentificacion
        fields = BaseDisplaySerializer.Meta.fields


class TipoDeIdentificacionSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipoDeIdentificacion
        fields = "__all__"


class TipoIdentificacionListarFormularioSerializer(serializers.ModelSerializer):
    """Listado para selects (p. ej. terceros): incluye codigo_dian para reglas de negocio."""

    class Meta:
        model = TipoDeIdentificacion
        fields = (
            "id",
            "descripcion",
            "codigo_dian",
            "requiere_nombre_completo",
            "reportar_direccion",
            "faclatam_id",
        )


class TerceroDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = Tercero

    def get_display_name(self, obj):
        nombre = (obj.nombre_persona_o_empresa or "").strip()
        identificacion = str(obj.identificacion or "").strip()
        if nombre and identificacion:
            return f"{nombre}-{identificacion}"
        return nombre or identificacion


class TerceroFkSerializer(serializers.ModelSerializer):
    class Meta:
        """Clase Meta para el serializador Tercero."""

        model = Tercero
        fields = "__all__"


class TerceroSerializer(serializers.ModelSerializer):
    # Campos para manejar teléfonos
    telefonos = serializers.ListField(
        child=serializers.DictField(),
        write_only=True,
        required=False,
        help_text="Lista de teléfonos del tercero",
    )

    # Campos para manejar vendedores
    vendedor = serializers.PrimaryKeyRelatedField(
        queryset=Vendedores.objects.all(),
        write_only=True,
        required=False,
        allow_null=True,
        help_text="ID del vendedor",
    )

    # Campos para manejar formas de pago
    formasDePagoPorDefecto = serializers.IntegerField(
        write_only=True,
        required=False,
        allow_null=True,
        help_text="ID de forma de pago por defecto",
    )

    formasDePagoProveedor = serializers.IntegerField(
        write_only=True,
        required=False,
        allow_null=True,
        help_text="ID de forma de pago para proveedor",
    )

    class Meta:
        model = Tercero
        fields = "__all__"

    def create(self, validated_data):
        """Crear tercero con manejo de relaciones"""
        # Extraer datos de relaciones
        telefonos_data = validated_data.pop("telefonos", [])
        # vendedor y centro_costo ya están en validated_data con sus source correctos
        # No necesitamos hacer pop, se asignarán automáticamente al crear el tercero
        forma_pago_defecto_id = validated_data.pop("formasDePagoPorDefecto", None)
        forma_pago_proveedor_id = validated_data.pop("formasDePagoProveedor", None)

        # Crear el tercero
        tercero = Tercero.objects.create(**validated_data)

        # Manejar teléfonos
        if telefonos_data:
            from ewoa.common.models.tercero import TerceroTelefono

            for telefono_data in telefonos_data:
                TerceroTelefono.objects.create(
                    tercero=tercero,
                    telefono=telefono_data.get("telefono", ""),
                    etiqueta=telefono_data.get("etiqueta", ""),
                    es_whatsapp=telefono_data.get("es_whatsapp", False),
                )

        # El vendedor se maneja automáticamente como ForeignKey

        # Manejar formas de pago
        if forma_pago_defecto_id:
            tercero.forma_de_pago_predeterminada_id = forma_pago_defecto_id
        if forma_pago_proveedor_id:
            tercero.forma_de_pago_proveedor_id = forma_pago_proveedor_id

        tercero.save()
        return tercero


class TerceroCreateSerializer(serializers.ModelSerializer):
    """Serializer específico para crear terceros desde el frontend"""

    # Mapeo de campos del frontend al modelo
    nit = serializers.CharField(source="identificacion", max_length=20)
    dv = serializers.CharField(
        source="digito_verificacion", max_length=1, required=False, allow_blank=True
    )
    docType = serializers.PrimaryKeyRelatedField(
        source="tipo_identificacion", queryset=TipoDeIdentificacion.objects.all()
    )
    descripcion = serializers.CharField(
        max_length=250, required=False, allow_blank=True
    )
    primerNombre = serializers.CharField(
        source="nombre_1", max_length=100, required=False, allow_blank=True
    )
    segundoNombre = serializers.CharField(
        source="nombre_2", max_length=100, required=False, allow_blank=True
    )
    apellido = serializers.CharField(
        source="apellido_1", max_length=100, required=False, allow_blank=True
    )
    segundoApellido = serializers.CharField(
        source="apellido_2", max_length=100, required=False, allow_blank=True
    )
    ciudad = serializers.PrimaryKeyRelatedField(
        queryset=Ciudad.objects.all(), required=False, allow_null=True
    )
    direccion = serializers.CharField(max_length=200, required=False, allow_blank=True)
    telefono = serializers.CharField(max_length=50, required=False, allow_blank=True)
    movil = serializers.CharField(max_length=50, required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True, allow_null=True)
    emailFe = serializers.EmailField(required=False, allow_blank=True, allow_null=True)
    naturalezaJuridica = serializers.ChoiceField(
        source="naturaleza_juridica",
        choices=[("N", "Natural"), ("J", "Jurídica")],
        default="N",
    )
    esDeclarante = serializers.BooleanField(source="es_declarante", default=False)
    esCliente = serializers.BooleanField(source="es_cliente", default=False)
    esProveedor = serializers.BooleanField(source="es_proveedor", default=False)
    activo = serializers.BooleanField(default=True)
    responsableDeIva = serializers.BooleanField(
        source="responsable_de_iva", default=False
    )
    actividadEconomica = serializers.PrimaryKeyRelatedField(
        source="actividad_economica",
        queryset=ActividadEconomica.objects.all(),
        required=False,
        allow_null=True,
    )
    autoRetenedorEnCompras = serializers.ChoiceField(
        source="autorretenedor_en_compra",
        choices=[("S", "Sí"), ("N", "No")],
        default="N",
    )
    agenteRetenedorEnVentas = serializers.ChoiceField(
        source="agente_retenedor_en_venta",
        choices=[("S", "Sí"), ("N", "No")],
        default="N",
    )
    contacto = serializers.CharField(max_length=100, required=False, allow_blank=True)
    paginaWeb = serializers.CharField(
        source="pagina_web", max_length=50, required=False, allow_blank=True
    )
    observaciones = serializers.CharField(
        max_length=200, required=False, allow_blank=True
    )
    tipoTercero = serializers.PrimaryKeyRelatedField(
        source="tipo_tercero",
        queryset=TipoTercero.objects.all(),
        required=False,
        allow_null=True,
    )
    centroCosto = serializers.PrimaryKeyRelatedField(
        source="centro_costo",
        queryset=CentroDeCosto.objects.all(),
        write_only=True,
        required=False,
        allow_null=True,
        help_text="ID del centro de costo",
    )
    vendedor = serializers.CharField(
        write_only=True,
        required=False,
        allow_null=True,
        allow_blank=True,
        help_text="ID del vendedor",
    )
    formasDePagoPorDefecto = serializers.PrimaryKeyRelatedField(
        source="forma_de_pago_predeterminada",
        queryset=FormaDePago.objects.all(),
        write_only=True,
        required=False,
        allow_null=True,
        help_text="ID de forma de pago por defecto",
    )
    formasDePagoProveedor = serializers.PrimaryKeyRelatedField(
        source="forma_de_pago_proveedor",
        queryset=FormaDePago.objects.all(),
        write_only=True,
        required=False,
        allow_null=True,
        help_text="ID de forma de pago para proveedor",
    )
    fechaNacimiento = serializers.DateField(
        source="fecha_nacimiento", allow_null=True, required=False
    )
    telefonos = serializers.ListField(
        child=serializers.DictField(),
        write_only=True,
        required=False,
        help_text="Lista de teléfonos del tercero",
    )

    # Campos para TerceroEmail
    correos = serializers.ListField(
        child=serializers.DictField(),
        write_only=True,
        required=False,
        help_text="Lista de correos del tercero",
    )

    # Campos para TerceroOperadorCrediticio
    operadorCrediticio = serializers.DictField(
        write_only=True, required=False, help_text="Datos del operador crediticio"
    )

    # Campos para TerceroDato
    datos = serializers.ListField(
        child=serializers.DictField(),
        write_only=True,
        required=False,
        help_text="Lista de datos adicionales del tercero",
    )

    # Campos para TerceroDireccionDespacho
    direccionesDespacho = serializers.ListField(
        child=serializers.DictField(),
        write_only=True,
        required=False,
        help_text="Lista de direcciones de despacho",
    )

    # Campo alternativo para direcciones (compatibilidad con frontend)
    direcciones = serializers.ListField(
        child=serializers.DictField(),
        write_only=True,
        required=False,
        help_text="Lista de direcciones del tercero",
    )

    # Campos para TerceroResponsabilidadDian
    responsabilidadesDian = serializers.ListField(
        child=serializers.DictField(),
        write_only=True,
        required=False,
        help_text="Lista de responsabilidades DIAN",
    )

    # Campos para TerceroTipoDeImpuestoDian
    tiposImpuestoDian = serializers.ListField(
        child=serializers.DictField(),
        write_only=True,
        required=False,
        help_text="Lista de tipos de impuesto DIAN",
    )

    # Campos alternativos para compatibilidad con frontend
    responsabilidades = serializers.ListField(
        child=serializers.DictField(),
        write_only=True,
        required=False,
        help_text="Lista de responsabilidades DIAN",
    )

    tiposImpuesto = serializers.ListField(
        child=serializers.DictField(),
        write_only=True,
        required=False,
        help_text="Lista de tipos de impuesto DIAN",
    )

    # Campo para etiquetas (puede recibir IDs o objetos con descripción)
    etiquetas = serializers.ListField(
        child=serializers.DictField(),
        required=False,
        help_text="Lista de etiquetas. Puede contener objetos con 'id' (existente) o 'descripcion' (nueva)",
    )

    class Meta:
        model = Tercero
        fields = [
            "nit",
            "dv",
            "docType",
            "descripcion",
            "primerNombre",
            "segundoNombre",
            "apellido",
            "segundoApellido",
            "ciudad",
            "direccion",
            "telefono",
            "movil",
            "email",
            "emailFe",
            "naturalezaJuridica",
            "esDeclarante",
            "esCliente",
            "esProveedor",
            "activo",
            "responsableDeIva",
            "actividadEconomica",
            "autoRetenedorEnCompras",
            "agenteRetenedorEnVentas",
            "contacto",
            "paginaWeb",
            "observaciones",
            "tipoTercero",
            "centroCosto",
            "vendedor",
            "formasDePagoPorDefecto",
            "formasDePagoProveedor",
            "fechaNacimiento",
            "telefonos",
            "correos",
            "operadorCrediticio",
            "datos",
            "direccionesDespacho",
            "direcciones",
            "responsabilidadesDian",
            "tiposImpuestoDian",
            "responsabilidades",
            "tiposImpuesto",
            "etiquetas",
        ]

    def to_internal_value(self, data):
        """Limpiar datos antes de la validación"""
        # Convertir strings vacíos a None para campos opcionales
        cleaned_data = {}
        for key, value in data.items():
            if value == "" and key in [
                "ciudad",
                "actividadEconomica",
                "tipoTercero",
                "formasDePagoPorDefecto",
                "formasDePagoProveedor",
                "email",
                "emailFe",
                "fechaNacimiento",
            ]:
                cleaned_data[key] = None
            elif key == "activo" and value is None:
                cleaned_data[key] = True  # Valor por defecto para activo
            else:
                cleaned_data[key] = value

        return super().to_internal_value(cleaned_data)

    def _manejar_etiquetas(self, etiquetas_data):
        """
        Manejar etiquetas que pueden ser existentes (con ID) o nuevas (solo descripción)

        Args:
            etiquetas_data (list): Lista de etiquetas con formato:
                - {'id': 1} para etiquetas existentes
                - {'descripcion': 'Nueva etiqueta'} para etiquetas nuevas

        Returns:
            list: Lista de IDs de etiquetas (existentes y creadas)
        """
        if not etiquetas_data:
            return []

        etiquetas_ids = []

        for etiqueta_data in etiquetas_data:
            if "id" in etiqueta_data and etiqueta_data["id"]:
                # Etiqueta existente
                etiquetas_ids.append(etiqueta_data["id"])
            elif "descripcion" in etiqueta_data and etiqueta_data["descripcion"]:
                # Etiqueta nueva - crear si no existe
                descripcion = etiqueta_data["descripcion"].strip()
                if descripcion:
                    etiqueta, created = Etiqueta.objects.get_or_create(
                        descripcion=descripcion, defaults={"descripcion": descripcion}
                    )
                    etiquetas_ids.append(etiqueta.id)

        return etiquetas_ids

    def create(self, validated_data):
        """Crear tercero con manejo de relaciones"""
        from django.db import transaction

        from ewoa.common.models.tercero import (
            DianResponsabilidad,
            DianTipoDeImpuesto,
            TerceroDato,
            TerceroDireccionDespacho,
            TerceroEmail,
            TerceroOperadorCrediticio,
            TerceroResponsabilidadDian,
            TerceroTelefono,
            TerceroTipoDeImpuestoDian,
        )

        # Extraer datos de relaciones
        telefonos_data = validated_data.pop("telefonos", [])
        emails_data = validated_data.pop("correos", [])
        operador_crediticio_data = validated_data.pop("operadorCrediticio", {})
        datos_data = validated_data.pop("datos", [])
        direcciones_despacho_data = validated_data.pop(
            "direccionesDespacho", []
        ) or validated_data.pop("direcciones", [])
        responsabilidades_dian_data = validated_data.pop("responsabilidadesDian", [])
        tipos_impuesto_dian_data = validated_data.pop("tiposImpuestoDian", [])
        # Campos alternativos del frontend
        responsabilidades_data = validated_data.pop("responsabilidades", [])
        tipos_impuesto_data = validated_data.pop("tiposImpuesto", [])
        etiquetas_data = validated_data.pop("etiquetas", [])

        # Manejar vendedor: convertir ID a objeto Vendedor
        vendedor_id = validated_data.pop("vendedor", None)
        if vendedor_id is not None and vendedor_id != "":
            try:
                # Convertir a int si viene como string
                if isinstance(vendedor_id, str) and vendedor_id.strip():
                    vendedor_id = int(vendedor_id)
                elif isinstance(vendedor_id, str) and not vendedor_id.strip():
                    vendedor_id = None

                if vendedor_id is not None:
                    validated_data["vendedor"] = Vendedores.objects.get(pk=vendedor_id)
            except (Vendedores.DoesNotExist, ValueError, TypeError) as e:
                if isinstance(e, Vendedores.DoesNotExist):
                    raise serializers.ValidationError(
                        {"vendedor": f"El vendedor con ID {vendedor_id} no existe."}
                    )
                else:
                    raise serializers.ValidationError(
                        {"vendedor": f"El ID del vendedor debe ser un número válido."}
                    )

        # Extraer campos que no van al modelo directamente
        telefono = validated_data.pop("telefono", "")
        movil = validated_data.pop("movil", "")
        email = validated_data.pop("email", "")
        emailFe = validated_data.pop("emailFe", "")
        naturaleza_juridica = validated_data.pop("naturalezaJuridica", "N")
        es_declarante = validated_data.pop("esDeclarante", False)
        es_cliente = validated_data.pop("esCliente", False)
        es_proveedor = validated_data.pop("esProveedor", False)
        auto_retenedor_en_compras = validated_data.pop("autoRetenedorEnCompras", "N")
        agente_retenedor_en_ventas = validated_data.pop("agenteRetenedorEnVentas", "N")

        try:
            with transaction.atomic(using=_alias_bd_actual()):
                tercero = Tercero.objects.create(**validated_data)

                telefonos_creados = set()
                if telefonos_data:
                    for telefono_data in telefonos_data:
                        telefono_numero = telefono_data.get("telefono")
                        if telefono_numero and telefono_numero not in telefonos_creados:
                            TerceroTelefono.objects.create(
                                tercero=tercero,
                                telefono=telefono_numero,
                                etiqueta=telefono_data.get("etiqueta", ""),
                                es_whatsapp=telefono_data.get("whatsapp", False),
                            )
                            telefonos_creados.add(telefono_numero)
                else:
                    if telefono:
                        TerceroTelefono.objects.create(
                            tercero=tercero,
                            telefono=telefono,
                            etiqueta="Principal",
                            es_whatsapp=False,
                        )
                    if movil:
                        TerceroTelefono.objects.create(
                            tercero=tercero,
                            telefono=movil,
                            etiqueta="Móvil",
                            es_whatsapp=True,
                        )

                # Un solo registro por correo: el front manda el mismo en email + emailFe + correos
                emails_por_clave: dict[str, dict] = {}
                if email:
                    _acumular_email_tercero(
                        emails_por_clave, email, envio_informes=True
                    )
                if emailFe:
                    _acumular_email_tercero(
                        emails_por_clave,
                        emailFe,
                        envio_factura_electronica=True,
                    )
                if emails_data:
                    for email_data in emails_data:
                        if not email_data.get("email"):
                            continue
                        _acumular_email_tercero(
                            emails_por_clave,
                            email_data.get("email"),
                            envio_informes=email_data.get("envio_informes", False),
                            envio_factura_electronica=email_data.get(
                                "envio_factura_electronica", False
                            ),
                            notificacion_resolucion=email_data.get(
                                "notificacion_resolucion", False
                            ),
                            notificacion_certificado_digital=email_data.get(
                                "notificacion_certificado_digital", False
                            ),
                            notificacion_folio=email_data.get(
                                "notificacion_folio", False
                            ),
                            notificacion_cartera=email_data.get(
                                "notificacion_cartera", False
                            ),
                        )
                for email_row in emails_por_clave.values():
                    TerceroEmail.objects.create(tercero=tercero, **email_row)

                # Manejar operador crediticio usando el servicio
                if operador_crediticio_data:
                    from ewoa.common.services.operador_crediticio_service import (
                        OperadorCrediticioService,
                    )

                    es_operador = operador_crediticio_data.get(
                        "es_operador_crediticio", False
                    )
                    es_predeterminado = operador_crediticio_data.get(
                        "es_operador_crediticio_predeterminado", False
                    )
                    operador_asociado = operador_crediticio_data.get(
                        "operador_crediticio_asociado_al_tercero"
                    )

                    if es_operador and es_predeterminado:
                        # Establecer como operador crediticio predeterminado
                        result = OperadorCrediticioService.establecer_operador_predeterminado(
                            tercero=tercero, es_predeterminado=True
                        )
                        if not result["success"]:
                            raise TerceroError(
                                message="Error al establecer operador crediticio predeterminado",
                                error=result["message"],
                                field="operadorCrediticio",
                                code="TER_005",
                            )
                    elif es_operador and not es_predeterminado:
                        TerceroOperadorCrediticio.objects.create(
                            tercero=tercero,
                            es_operador_crediticio=True,
                            es_operador_crediticio_predeterminado=False,
                            operador_crediticio_asociado_al_tercero=None,
                        )
                    elif not es_operador and operador_asociado:
                        # Establecer operador crediticio asociado
                        operador_asociado_id = None
                        if isinstance(operador_asociado, dict):
                            operador_asociado_id = operador_asociado.get(
                                "value"
                            ) or operador_asociado.get("id")
                        else:
                            operador_asociado_id = operador_asociado

                        if operador_asociado_id:
                            result = (
                                OperadorCrediticioService.establecer_operador_asociado(
                                    tercero=tercero,
                                    operador_asociado_id=operador_asociado_id,
                                )
                            )
                            if not result["success"]:
                                raise TerceroError(
                                    message="Error al establecer operador crediticio asociado",
                                    error=result["message"],
                                    field="operadorCrediticio",
                                    code="TER_006",
                                )
                    else:
                        TerceroOperadorCrediticio.objects.create(
                            tercero=tercero,
                            es_operador_crediticio=False,
                            es_operador_crediticio_predeterminado=False,
                            operador_crediticio_asociado_al_tercero=None,
                        )

                # Manejar datos - siempre crear los dos por defecto (misma BD)
                # Crear datos por defecto
                datos_por_defecto = [
                    {
                        "dato": "procedencia",
                        "valor_numerico": 0,
                        "valor_texto": None,
                        "valor_booleano": None,
                    },
                    {
                        "dato": "factura_exportacion",
                        "valor_numerico": None,
                        "valor_texto": None,
                        "valor_booleano": False,
                    },
                ]

                # Procesar datos del frontend si existen
                if datos_data:
                    # Crear un diccionario para buscar datos específicos del frontend
                    datos_frontend = {
                        dato.get("dato"): dato
                        for dato in datos_data
                        if dato.get("dato")
                    }

                    # Crear datos por defecto, pero usar valores del frontend si existen
                    for dato_defecto in datos_por_defecto:
                        dato_nombre = dato_defecto["dato"]
                        if dato_nombre in datos_frontend:
                            dato_frontend = datos_frontend[dato_nombre]
                            TerceroDato.objects.create(
                                tercero=tercero,
                                dato=dato_nombre,
                                valor_texto=dato_frontend.get("valor_texto"),
                                valor_numerico=dato_frontend.get("valor_numerico"),
                                valor_booleano=dato_frontend.get("valor_booleano"),
                            )
                        else:
                            TerceroDato.objects.create(
                                tercero=tercero,
                                dato=dato_nombre,
                                valor_texto=dato_defecto["valor_texto"],
                                valor_numerico=dato_defecto["valor_numerico"],
                                valor_booleano=dato_defecto["valor_booleano"],
                            )
                else:
                    for dato_defecto in datos_por_defecto:
                        TerceroDato.objects.create(
                            tercero=tercero,
                            dato=dato_defecto["dato"],
                            valor_texto=dato_defecto["valor_texto"],
                            valor_numerico=dato_defecto["valor_numerico"],
                            valor_booleano=dato_defecto["valor_booleano"],
                        )

                # Manejar direcciones de despacho
                if direcciones_despacho_data:
                    for direccion_data in direcciones_despacho_data:
                        ciudad_id = direccion_data.get("ciudad_id")
                        if ciudad_id:
                            # Convertir a entero si viene como string
                            if isinstance(ciudad_id, str):
                                try:
                                    ciudad_id = int(ciudad_id)
                                except (ValueError, TypeError):
                                    continue
                            TerceroDireccionDespacho.objects.create(
                                tercero=tercero,
                                numero_direccion=direccion_data.get(
                                    "numero_direccion", 1
                                ),
                                ciudad_id=ciudad_id,
                                direccion=direccion_data.get("direccion", ""),
                                telefono=direccion_data.get("telefono", ""),
                            )

                # Manejar responsabilidades DIAN - priorizar campos del frontend
                responsabilidades_final = (
                    responsabilidades_data or responsabilidades_dian_data
                )
                if responsabilidades_final:
                    for responsabilidad_data in responsabilidades_final:
                        # Si viene como objeto, extraer el ID
                        if isinstance(responsabilidad_data, dict):
                            responsabilidad_id = responsabilidad_data.get(
                                "responsabilidad_id"
                            ) or responsabilidad_data.get("id")
                        else:
                            # Si viene como ID directo
                            responsabilidad_id = responsabilidad_data

                        if responsabilidad_id:
                            try:
                                responsabilidad = DianResponsabilidad.objects.get(
                                    id=responsabilidad_id
                                )
                                TerceroResponsabilidadDian.objects.create(
                                    tercero=tercero, responsabilidad=responsabilidad
                                )
                            except DianResponsabilidad.DoesNotExist:
                                pass

                # Manejar tipos de impuesto DIAN - priorizar campos del frontend
                tipos_impuesto_final = tipos_impuesto_data or tipos_impuesto_dian_data
                if tipos_impuesto_final:
                    for tipo_impuesto_data in tipos_impuesto_final:
                        # Si viene como objeto, extraer el ID
                        if isinstance(tipo_impuesto_data, dict):
                            tipo_impuesto_id = tipo_impuesto_data.get(
                                "tipo_impuesto_id"
                            ) or tipo_impuesto_data.get("id")
                        else:
                            # Si viene como ID directo
                            tipo_impuesto_id = tipo_impuesto_data

                        if tipo_impuesto_id:
                            try:
                                tipo_impuesto = DianTipoDeImpuesto.objects.get(
                                    id=tipo_impuesto_id
                                )
                                TerceroTipoDeImpuestoDian.objects.create(
                                    tercero=tercero, tipo_de_impuesto=tipo_impuesto
                                )
                            except DianTipoDeImpuesto.DoesNotExist:
                                pass

                # Manejar etiquetas (existentes y nuevas)
                if etiquetas_data:
                    etiquetas_ids = self._manejar_etiquetas(etiquetas_data)
                    tercero.etiquetas.set(etiquetas_ids)

                # El vendedor se maneja automáticamente como ForeignKey
                from ewoa.marketing.services.campania_cumpleanos_trigger_service import (
                    programar_cumpleanos_si_aplica,
                )

                programar_cumpleanos_si_aplica(tercero.id, tercero.fecha_nacimiento)
                return tercero

        except IntegrityError as e:
            error_data = TerceroErrorHandler.handle_integrity_error(e)
            raise TerceroError(
                message=error_data["message"],
                error=error_data["detail"],
                field=error_data["field"],
                code=error_data["code"],
                raw_error=str(e),
            )
        except ValidationError as e:
            error_data = TerceroErrorHandler.handle_validation_error(e)
            raise serializers.ValidationError(
                TerceroErrorHandler.format_error_response("validation", error_data)
            )
        except DataError as e:
            # Manejar errores de PostgreSQL cuando un valor excede el límite
            # Re-lanzar el DataError para que el servicio lo maneje
            # El servicio tiene mejor contexto para identificar el campo problemático
            raise
        except Exception as e:
            # Manejar otros errores inesperados
            raise serializers.ValidationError(
                {
                    "message": "Error inesperado",
                    "error": "Ha ocurrido un error inesperado. Por favor, intente nuevamente.",
                    "errors": {
                        "general": [
                            {
                                "code": "TER_999",
                                "message": "Error inesperado del servidor",
                                "field": "general",
                            }
                        ]
                    },
                }
            )

    def update(self, instance, validated_data):
        """Actualizar tercero con manejo de relaciones existentes"""
        from django.db import transaction

        from ewoa.common.models.tercero import (
            DianResponsabilidad,
            DianTipoDeImpuesto,
            TerceroDato,
            TerceroDireccionDespacho,
            TerceroEmail,
            TerceroOperadorCrediticio,
            TerceroResponsabilidadDian,
            TerceroTelefono,
            TerceroTipoDeImpuestoDian,
        )

        # Guardar datos originales para verificar qué campos se enviaron
        original_data = self.initial_data if hasattr(self, "initial_data") else {}
        fecha_nacimiento_anterior = instance.fecha_nacimiento

        # Verificar si los campos fueron enviados en el request (aunque estén vacíos)
        correos_was_sent = "correos" in original_data
        telefonos_was_sent = "telefonos" in original_data
        direcciones_was_sent = (
            "direccionesDespacho" in original_data or "direcciones" in original_data
        )

        # Extraer datos de relaciones
        telefonos_data = validated_data.pop("telefonos", [])
        emails_data = validated_data.pop("correos", [])
        operador_crediticio_data = validated_data.pop("operadorCrediticio", {})
        datos_data = validated_data.pop("datos", [])
        direcciones_despacho_data = validated_data.pop(
            "direccionesDespacho", []
        ) or validated_data.pop("direcciones", [])
        responsabilidades_dian_data = validated_data.pop("responsabilidadesDian", [])
        tipos_impuesto_dian_data = validated_data.pop("tiposImpuestoDian", [])
        # Campos alternativos del frontend
        responsabilidades_data = validated_data.pop("responsabilidades", [])
        tipos_impuesto_data = validated_data.pop("tiposImpuesto", [])
        etiquetas_data = validated_data.pop("etiquetas", [])

        # Manejar vendedor: convertir ID a objeto Vendedor
        vendedor_id = validated_data.pop("vendedor", None)
        if vendedor_id is not None and vendedor_id != "":
            try:
                # Convertir a int si viene como string
                if isinstance(vendedor_id, str) and vendedor_id.strip():
                    vendedor_id = int(vendedor_id)
                elif isinstance(vendedor_id, str) and not vendedor_id.strip():
                    vendedor_id = None

                if vendedor_id is not None:
                    validated_data["vendedor"] = Vendedores.objects.get(pk=vendedor_id)
            except (Vendedores.DoesNotExist, ValueError, TypeError) as e:
                if isinstance(e, Vendedores.DoesNotExist):
                    raise serializers.ValidationError(
                        {"vendedor": f"El vendedor con ID {vendedor_id} no existe."}
                    )
                else:
                    raise serializers.ValidationError(
                        {"vendedor": f"El ID del vendedor debe ser un número válido."}
                    )
        elif "vendedor" in validated_data:
            validated_data["vendedor"] = None

        # Extraer campos que no van al modelo directamente
        telefono = validated_data.pop("telefono", "")
        movil = validated_data.pop("movil", "")
        email = validated_data.pop("email", "")
        emailFe = validated_data.pop("emailFe", "")
        naturaleza_juridica = validated_data.pop("naturalezaJuridica", "N")
        es_declarante = validated_data.pop("esDeclarante", False)
        es_cliente = validated_data.pop("esCliente", False)
        es_proveedor = validated_data.pop("esProveedor", False)
        auto_retenedor_en_compras = validated_data.pop("autoRetenedorEnCompras", "N")
        agente_retenedor_en_ventas = validated_data.pop("agenteRetenedorEnVentas", "N")

        try:
            with transaction.atomic(using=_alias_bd_actual()):
                for attr, value in validated_data.items():
                    setattr(instance, attr, value)
                instance.save()

            if telefonos_was_sent:
                instance.telefonos_tercero.all().delete()
                for telefono_data in telefonos_data:
                    TerceroTelefono.objects.create(
                        tercero=instance,
                        telefono=telefono_data.get("telefono"),
                        etiqueta=telefono_data.get("etiqueta", ""),
                        es_whatsapp=telefono_data.get("whatsapp", False),
                    )

            if correos_was_sent:
                instance.emails_tercero.all().delete()
                emails_por_clave: dict[str, dict] = {}
                for email_data in emails_data:
                    if not email_data.get("email"):
                        continue
                    _acumular_email_tercero(
                        emails_por_clave,
                        email_data.get("email"),
                        envio_informes=email_data.get("envio_informes", False),
                        envio_factura_electronica=email_data.get(
                            "envio_factura_electronica", False
                        ),
                        notificacion_resolucion=email_data.get(
                            "notificacion_resolucion", False
                        ),
                        notificacion_certificado_digital=email_data.get(
                            "notificacion_certificado_digital", False
                        ),
                        notificacion_folio=email_data.get("notificacion_folio", False),
                        notificacion_cartera=email_data.get(
                            "notificacion_cartera", False
                        ),
                    )
                for email_row in emails_por_clave.values():
                    TerceroEmail.objects.create(tercero=instance, **email_row)

            # Manejar direcciones - eliminar existentes y crear nuevos solo si fue enviado en el request
            if direcciones_was_sent:
                # Eliminar direcciones existentes
                instance.direcciones_despacho.all().delete()

                # Crear nuevas direcciones solo si hay datos
                for direccion_data in direcciones_despacho_data:
                    ciudad_id = direccion_data.get("ciudad_id")
                    if ciudad_id:
                        # Convertir a entero si viene como string
                        if isinstance(ciudad_id, str):
                            try:
                                ciudad_id = int(ciudad_id)
                            except (ValueError, TypeError):
                                continue
                        TerceroDireccionDespacho.objects.create(
                            tercero=instance,
                            numero_direccion=direccion_data.get("numero_direccion", 1),
                            ciudad_id=ciudad_id,
                            direccion=direccion_data.get("direccion", ""),
                            telefono=direccion_data.get("telefono", ""),
                        )

            # Manejar datos - eliminar existentes y crear nuevos
            if datos_data:
                # Eliminar datos existentes
                instance.datos_tercero.all().delete()

                # Crear nuevos datos
                for dato_data in datos_data:
                    TerceroDato.objects.create(
                        tercero=instance,
                        dato=dato_data.get("dato", ""),
                        valor_texto=dato_data.get("valor_texto"),
                        valor_numerico=dato_data.get("valor_numerico"),
                        valor_booleano=dato_data.get("valor_booleano"),
                    )

            # Manejar responsabilidades - eliminar existentes y crear nuevos
            responsabilidades_final = (
                responsabilidades_data or responsabilidades_dian_data
            )
            # Siempre eliminar responsabilidades existentes si se envía el campo
            if (
                "responsabilidades" in original_data
                or "responsabilidadesDian" in original_data
            ):
                instance.responsabilidades_dian.all().delete()

                # Crear nuevas responsabilidades solo si hay datos
                if responsabilidades_final:
                    for responsabilidad_data in responsabilidades_final:
                        if isinstance(responsabilidad_data, dict):
                            responsabilidad_id = responsabilidad_data.get(
                                "responsabilidad_id"
                            ) or responsabilidad_data.get("id")
                        else:
                            responsabilidad_id = responsabilidad_data

                        if responsabilidad_id:
                            try:
                                responsabilidad = DianResponsabilidad.objects.get(
                                    id=responsabilidad_id
                                )
                                TerceroResponsabilidadDian.objects.create(
                                    tercero=instance, responsabilidad=responsabilidad
                                )
                            except DianResponsabilidad.DoesNotExist:
                                pass

            # Manejar tipos de impuesto - eliminar existentes y crear nuevos
            tipos_impuesto_final = tipos_impuesto_data or tipos_impuesto_dian_data
            # Siempre eliminar tipos de impuesto existentes si se envía el campo
            if "tiposImpuesto" in original_data or "tiposImpuestoDian" in original_data:
                instance.tipos_de_impuesto_dian.all().delete()

                # Crear nuevos tipos de impuesto solo si hay datos
                if tipos_impuesto_final:
                    for tipo_impuesto_data in tipos_impuesto_final:
                        if isinstance(tipo_impuesto_data, dict):
                            tipo_impuesto_id = tipo_impuesto_data.get(
                                "tipo_impuesto_id"
                            ) or tipo_impuesto_data.get("id")
                        else:
                            tipo_impuesto_id = tipo_impuesto_data

                        if tipo_impuesto_id:
                            try:
                                tipo_impuesto = DianTipoDeImpuesto.objects.get(
                                    id=tipo_impuesto_id
                                )
                                TerceroTipoDeImpuestoDian.objects.create(
                                    tercero=instance, tipo_de_impuesto=tipo_impuesto
                                )
                            except DianTipoDeImpuesto.DoesNotExist:
                                pass

            # Manejar etiquetas - eliminar existentes y crear nuevas
            if etiquetas_data is not None:
                etiquetas_ids = self._manejar_etiquetas(etiquetas_data)
                instance.etiquetas.set(etiquetas_ids)

            # Manejar operador crediticio usando el servicio
            if operador_crediticio_data:
                from ewoa.common.services.operador_crediticio_service import (
                    OperadorCrediticioService,
                )

                es_operador = operador_crediticio_data.get(
                    "es_operador_crediticio", False
                )
                es_predeterminado = operador_crediticio_data.get(
                    "es_operador_crediticio_predeterminado", False
                )
                operador_asociado = operador_crediticio_data.get(
                    "operador_crediticio_asociado_al_tercero"
                )

                if es_operador and es_predeterminado:
                    # Establecer como operador crediticio predeterminado
                    result = (
                        OperadorCrediticioService.establecer_operador_predeterminado(
                            tercero=instance, es_predeterminado=True
                        )
                    )
                    if not result["success"]:
                        raise TerceroError(
                            message="Error al establecer operador crediticio predeterminado",
                            error=result["message"],
                            field="operadorCrediticio",
                            code="TER_005",
                        )
                elif es_operador and not es_predeterminado:
                    TerceroOperadorCrediticio.objects.filter(tercero=instance).delete()
                    TerceroOperadorCrediticio.objects.create(
                        tercero=instance,
                        es_operador_crediticio=True,
                        es_operador_crediticio_predeterminado=False,
                        operador_crediticio_asociado_al_tercero=None,
                    )
                elif not es_operador and operador_asociado:
                    # Establecer operador crediticio asociado
                    operador_asociado_id = None
                    if isinstance(operador_asociado, dict):
                        operador_asociado_id = operador_asociado.get(
                            "value"
                        ) or operador_asociado.get("id")
                    else:
                        operador_asociado_id = operador_asociado

                    if operador_asociado_id:
                        result = OperadorCrediticioService.establecer_operador_asociado(
                            tercero=instance, operador_asociado_id=operador_asociado_id
                        )
                        if not result["success"]:
                            raise TerceroError(
                                message="Error al establecer operador crediticio asociado",
                                error=result["message"],
                                field="operadorCrediticio",
                                code="TER_006",
                            )
                else:
                    TerceroOperadorCrediticio.objects.filter(tercero=instance).delete()
                    TerceroOperadorCrediticio.objects.create(
                        tercero=instance,
                        es_operador_crediticio=False,
                        es_operador_crediticio_predeterminado=False,
                        operador_crediticio_asociado_al_tercero=None,
                    )

            if "fechaNacimiento" in original_data or correos_was_sent:
                from ewoa.marketing.services.campania_cumpleanos_trigger_service import (
                    programar_cumpleanos_si_aplica,
                )

                programar_cumpleanos_si_aplica(
                    instance.id,
                    instance.fecha_nacimiento,
                    fecha_nacimiento_anterior=fecha_nacimiento_anterior,
                    correos_actualizados=correos_was_sent,
                )

            return instance

        except IntegrityError as e:
            error_data = TerceroErrorHandler.handle_integrity_error(e)
            raise TerceroError(
                message=error_data["message"],
                error=error_data["detail"],
                field=error_data["field"],
                code=error_data["code"],
                raw_error=str(e),
            )
        except ValidationError as e:
            error_data = TerceroErrorHandler.handle_validation_error(e)
            raise serializers.ValidationError(
                TerceroErrorHandler.format_error_response("validation", error_data)
            )
        except DataError as e:
            # Manejar errores de PostgreSQL cuando un valor excede el límite
            # Re-lanzar el DataError para que el servicio lo maneje
            # El servicio tiene mejor contexto para identificar el campo problemático
            raise
        except Exception as e:
            # Manejar otros errores inesperados
            raise serializers.ValidationError(
                {
                    "message": "Error inesperado",
                    "error": "Ha ocurrido un error inesperado. Por favor, intente nuevamente.",
                    "errors": {
                        "general": [
                            {
                                "code": "TER_999",
                                "message": "Error inesperado del servidor",
                                "field": "general",
                            }
                        ]
                    },
                }
            )


class TipoTerceroSerializer(serializers.ModelSerializer):

    class Meta:
        model = TipoTercero
        fields = "__all__"


class TerceroTelefonoSerializer(serializers.ModelSerializer):
    class Meta:
        model = TerceroTelefono
        fields = "__all__"


class TerceroEmailSerializer(serializers.ModelSerializer):
    class Meta:
        model = TerceroEmail
        fields = "__all__"


class TerceroOperadorCrediticioSerializer(serializers.ModelSerializer):
    class Meta:
        model = TerceroOperadorCrediticio
        fields = "__all__"


class TerceroOperadorCrediticioDisplaySerializer(serializers.ModelSerializer):
    """Serializer para operadores crediticios con información de display"""

    tercero_id = serializers.IntegerField(source="tercero.id", read_only=True)
    tercero_nit = serializers.CharField(source="tercero.identificacion", read_only=True)
    tercero_nombre = serializers.CharField(
        source="tercero.nombre_persona_o_empresa", read_only=True
    )
    tercero_descripcion = serializers.CharField(
        source="tercero.descripcion", read_only=True
    )
    display_name = serializers.SerializerMethodField()

    def get_display_name(self, obj):
        """Retorna el nombre completo del tercero para display"""
        return obj.tercero.nombre_persona_o_empresa

    class Meta:
        model = TerceroOperadorCrediticio
        fields = [
            "id",
            "tercero_id",
            "tercero_nit",
            "tercero_nombre",
            "tercero_descripcion",
            "display_name",
            "es_operador_crediticio",
            "es_operador_crediticio_predeterminado",
            "operador_crediticio_asociado_al_tercero",
        ]


class TerceroDireccionDespachoSerializer(serializers.ModelSerializer):
    class Meta:
        model = TerceroDireccionDespacho
        fields = "__all__"


class TerceroDatoSerializer(serializers.ModelSerializer):
    class Meta:
        model = TerceroDato
        fields = "__all__"


class TerceroTelefonoDetailSerializer(serializers.ModelSerializer):
    """Serializer para teléfonos con información completa"""

    class Meta:
        model = TerceroTelefono
        fields = ["id", "telefono", "etiqueta", "es_whatsapp"]


class TerceroEmailDetailSerializer(serializers.ModelSerializer):
    """Serializer para emails con información completa"""

    class Meta:
        model = TerceroEmail
        fields = [
            "id",
            "email",
            "envio_informes",
            "envio_factura_electronica",
            "notificacion_resolucion",
            "notificacion_certificado_digital",
            "notificacion_folio",
            "notificacion_cartera",
        ]


class TerceroDireccionDetailSerializer(serializers.ModelSerializer):
    """Serializer para direcciones con información completa"""

    ciudad_nombre = serializers.CharField(source="ciudad.descripcion", read_only=True)

    class Meta:
        model = TerceroDireccionDespacho
        fields = [
            "id",
            "numero_direccion",
            "ciudad_id",
            "ciudad_nombre",
            "direccion",
            "telefono",
        ]


class TerceroDatoDetailSerializer(serializers.ModelSerializer):
    """Serializer para datos adicionales con información completa"""

    class Meta:
        model = TerceroDato
        fields = ["id", "dato", "valor_texto", "valor_numerico", "valor_booleano"]


class TerceroResponsabilidadDetailSerializer(serializers.ModelSerializer):
    """Serializer para responsabilidades DIAN con información completa"""

    responsabilidad_nombre = serializers.CharField(
        source="responsabilidad.descripcion", read_only=True
    )
    descripcion = serializers.CharField(
        source="responsabilidad.descripcion", read_only=True
    )
    tipo = serializers.CharField(source="responsabilidad.tipo", read_only=True)

    class Meta:
        model = TerceroResponsabilidadDian
        fields = [
            "id",
            "responsabilidad_id",
            "responsabilidad_nombre",
            "descripcion",
            "tipo",
        ]


class TerceroTipoImpuestoDetailSerializer(serializers.ModelSerializer):
    """Serializer para tipos de impuesto DIAN con información completa"""

    tipo_impuesto_id = serializers.IntegerField(
        source="tipo_de_impuesto.id", read_only=True
    )
    tipo_impuesto_nombre = serializers.CharField(
        source="tipo_de_impuesto.descripcion", read_only=True
    )

    descripcion = serializers.CharField(
        source="tipo_de_impuesto.descripcion", read_only=True
    )
    categoria = serializers.CharField(
        source="tipo_de_impuesto.categoria", read_only=True
    )

    class Meta:
        model = TerceroTipoDeImpuestoDian
        fields = [
            "id",
            "tipo_impuesto_id",
            "tipo_impuesto_nombre",
            "descripcion",
            "categoria",
        ]


class EtiquetaDetailSerializer(serializers.ModelSerializer):
    """Serializer para etiquetas con información completa"""

    class Meta:
        model = Etiqueta
        fields = ["id", "descripcion"]


class TerceroOperadorCrediticioDetailSerializer(serializers.ModelSerializer):
    """Serializer para operador crediticio en detalle de tercero"""

    es_operador_crediticio = serializers.BooleanField()
    es_operador_crediticio_predeterminado = serializers.BooleanField()
    operador_crediticio_asociado_al_tercero = serializers.SerializerMethodField()

    def get_operador_crediticio_asociado_al_tercero(self, obj):
        """Retorna información del operador crediticio asociado si existe"""
        if obj.operador_crediticio_asociado_al_tercero:
            return {
                "id": obj.operador_crediticio_asociado_al_tercero.id,
                "nit": obj.operador_crediticio_asociado_al_tercero.identificacion,
                "nombre": obj.operador_crediticio_asociado_al_tercero.nombre_persona_o_empresa,
                "descripcion": obj.operador_crediticio_asociado_al_tercero.descripcion,
            }
        return None

    class Meta:
        model = TerceroOperadorCrediticio
        fields = [
            "es_operador_crediticio",
            "es_operador_crediticio_predeterminado",
            "operador_crediticio_asociado_al_tercero",
        ]


class TerceroReadSerializer(serializers.ModelSerializer):
    """Serializer para listar terceros con solo el primer teléfono y correo"""

    # Campos principales
    nit = serializers.CharField(source="identificacion")
    dv = serializers.CharField(source="digito_verificacion")
    docType = serializers.IntegerField(source="tipo_identificacion.id")
    descripcion = serializers.CharField()
    primerNombre = serializers.CharField(source="nombre_1")
    segundoNombre = serializers.CharField(source="nombre_2")
    apellido = serializers.CharField(source="apellido_1")
    segundoApellido = serializers.CharField(source="apellido_2")
    ciudad = serializers.IntegerField(source="ciudad.id", allow_null=True)
    ciudad_descripcion = serializers.CharField(
        source="ciudad.descripcion",
        allow_null=True,
        required=False,
        read_only=True,
        default=None,
    )
    direccion = serializers.CharField(allow_null=True)
    telefono = serializers.CharField(allow_null=True)
    movil = serializers.CharField(allow_null=True)
    email = serializers.CharField(allow_null=True)
    emailFe = serializers.CharField(source="email_fe", allow_null=True)
    naturalezaJuridica = serializers.CharField(source="naturaleza_juridica")
    esDeclarante = serializers.BooleanField(source="es_declarante")
    esCliente = serializers.BooleanField(source="es_cliente")
    esProveedor = serializers.BooleanField(source="es_proveedor")
    responsableDeIva = serializers.BooleanField(source="responsable_de_iva")
    actividadEconomica = serializers.IntegerField(
        source="actividad_economica.id", allow_null=True
    )
    autoRetenedorEnCompras = serializers.CharField(source="autorretenedor_en_compra")
    agenteRetenedorEnVentas = serializers.CharField(source="agente_retenedor_en_venta")
    contacto = serializers.CharField(allow_null=True)
    paginaWeb = serializers.CharField(source="pagina_web", allow_null=True)
    observaciones = serializers.CharField(allow_null=True)
    tipoTercero = serializers.IntegerField(source="tipo_tercero.id", allow_null=True)
    vendedor = serializers.IntegerField(source="vendedor.id", allow_null=True)
    centroCosto = serializers.IntegerField(source="centro_costo.id", allow_null=True)
    formasDePagoPorDefecto = serializers.IntegerField(
        source="forma_de_pago_predeterminada.id", allow_null=True
    )
    formasDePagoProveedor = serializers.IntegerField(
        source="forma_de_pago_proveedor.id", allow_null=True
    )
    fechaNacimiento = serializers.DateField(
        source="fecha_nacimiento", allow_null=True, required=False
    )

    # Solo el primer teléfono y correo
    primerTelefono = serializers.SerializerMethodField()
    primerCorreo = serializers.SerializerMethodField()

    def get_primerTelefono(self, obj):
        """Obtener el primer teléfono del tercero"""
        try:
            primer_telefono = obj.telefonos_tercero.first()
            if primer_telefono:
                return primer_telefono.telefono
        except Exception:
            pass
        return None

    def get_primerCorreo(self, obj):
        """Obtener el primer correo del tercero"""
        try:
            primer_correo = obj.emails_tercero.first()
            if primer_correo:
                return primer_correo.email
        except Exception:
            pass
        return None

    class Meta:
        model = Tercero
        fields = [
            "id",
            "nit",
            "dv",
            "docType",
            "descripcion",
            "primerNombre",
            "segundoNombre",
            "apellido",
            "segundoApellido",
            "activo",
            "ciudad",
            "ciudad_descripcion",
            "direccion",
            "telefono",
            "movil",
            "email",
            "emailFe",
            "naturalezaJuridica",
            "esDeclarante",
            "esCliente",
            "esProveedor",
            "responsableDeIva",
            "actividadEconomica",
            "autoRetenedorEnCompras",
            "agenteRetenedorEnVentas",
            "contacto",
            "paginaWeb",
            "observaciones",
            "tipoTercero",
            "vendedor",
            "centroCosto",
            "formasDePagoPorDefecto",
            "formasDePagoProveedor",
            "fechaNacimiento",
            "primerTelefono",
            "primerCorreo",
            "updated_at",
        ]


class TerceroDetailSerializer(serializers.ModelSerializer):
    """Serializer completo para terceros con todas sus relaciones"""

    # Campos principales
    nit = serializers.CharField(source="identificacion")
    dv = serializers.CharField(source="digito_verificacion")
    docType = serializers.IntegerField(source="tipo_identificacion.id")
    descripcion = serializers.CharField()
    primerNombre = serializers.CharField(source="nombre_1")
    segundoNombre = serializers.CharField(source="nombre_2")
    apellido = serializers.CharField(source="apellido_1")
    segundoApellido = serializers.CharField(source="apellido_2")
    ciudad = serializers.IntegerField(source="ciudad.id", allow_null=True)
    ciudad_descripcion = serializers.CharField(
        source="ciudad.descripcion",
        allow_null=True,
        required=False,
        read_only=True,
        default=None,
    )
    direccion = serializers.CharField(allow_null=True)
    telefono = serializers.CharField(allow_null=True)
    movil = serializers.CharField(allow_null=True)
    email = serializers.CharField(allow_null=True)
    emailFe = serializers.CharField(source="email_fe", allow_null=True)
    naturalezaJuridica = serializers.CharField(source="naturaleza_juridica")
    esDeclarante = serializers.BooleanField(source="es_declarante")
    esCliente = serializers.BooleanField(source="es_cliente")
    esProveedor = serializers.BooleanField(source="es_proveedor")
    responsableDeIva = serializers.BooleanField(source="responsable_de_iva")
    actividadEconomica = serializers.IntegerField(
        source="actividad_economica.id", allow_null=True
    )
    autoRetenedorEnCompras = serializers.CharField(source="autorretenedor_en_compra")
    agenteRetenedorEnVentas = serializers.CharField(source="agente_retenedor_en_venta")
    contacto = serializers.CharField(allow_null=True)
    paginaWeb = serializers.CharField(source="pagina_web", allow_null=True)
    observaciones = serializers.CharField(allow_null=True)
    tipoTercero = serializers.IntegerField(source="tipo_tercero.id", allow_null=True)
    vendedor = serializers.IntegerField(source="vendedor.id", allow_null=True)
    centroCosto = serializers.IntegerField(source="centro_costo.id", allow_null=True)
    formasDePagoPorDefecto = serializers.IntegerField(
        source="forma_de_pago_predeterminada.id", allow_null=True
    )
    formasDePagoProveedor = serializers.IntegerField(
        source="forma_de_pago_proveedor.id", allow_null=True
    )
    fechaNacimiento = serializers.DateField(
        source="fecha_nacimiento", allow_null=True, required=False
    )

    # Relaciones con objetos completos
    telefonos = TerceroTelefonoDetailSerializer(
        source="telefonos_tercero", many=True, read_only=True
    )
    correos = TerceroEmailDetailSerializer(
        source="emails_tercero", many=True, read_only=True
    )
    direcciones = TerceroDireccionDetailSerializer(
        source="direcciones_despacho", many=True, read_only=True
    )
    datosAdicionales = TerceroDatoDetailSerializer(
        source="datos_tercero", many=True, read_only=True
    )
    responsabilidades = TerceroResponsabilidadDetailSerializer(
        source="responsabilidades_dian", many=True, read_only=True
    )
    tiposImpuesto = TerceroTipoImpuestoDetailSerializer(
        source="tipos_de_impuesto_dian", many=True, read_only=True
    )
    etiquetas = EtiquetaDetailSerializer(many=True, read_only=True)
    operadorCrediticio = TerceroOperadorCrediticioDetailSerializer(
        source="operador_crediticio", read_only=True
    )

    class Meta:
        model = Tercero
        fields = [
            "id",
            "nit",
            "dv",
            "docType",
            "descripcion",
            "primerNombre",
            "segundoNombre",
            "apellido",
            "segundoApellido",
            "activo",
            "ciudad",
            "ciudad_descripcion",
            "direccion",
            "telefono",
            "movil",
            "email",
            "emailFe",
            "naturalezaJuridica",
            "esDeclarante",
            "esCliente",
            "esProveedor",
            "responsableDeIva",
            "actividadEconomica",
            "autoRetenedorEnCompras",
            "agenteRetenedorEnVentas",
            "contacto",
            "paginaWeb",
            "observaciones",
            "tipoTercero",
            "vendedor",
            "centroCosto",
            "formasDePagoPorDefecto",
            "formasDePagoProveedor",
            "fechaNacimiento",
            "telefonos",
            "correos",
            "direcciones",
            "datosAdicionales",
            "responsabilidades",
            "tiposImpuesto",
            "etiquetas",
            "operadorCrediticio",
        ]


class DianTipoDeImpuestoSerializer(serializers.ModelSerializer):
    class Meta:
        model = DianTipoDeImpuesto
        fields = "__all__"


class DianResponsabilidadSerializer(serializers.ModelSerializer):
    class Meta:
        model = DianResponsabilidad
        fields = "__all__"


class TerceroResponsabilidadDianSerializer(serializers.ModelSerializer):
    class Meta:
        model = TerceroResponsabilidadDian
        fields = "__all__"


class TerceroTipoDeImpuestoDianSerializer(serializers.ModelSerializer):
    class Meta:
        model = TerceroTipoDeImpuestoDian
        fields = "__all__"


class NomenclaturaDireccionesDianSerializer(serializers.ModelSerializer):
    class Meta:
        model = NomenclaturaDireccionesDian
        fields = "__all__"
