"""
Servicio para manejar la lógica de negocio de Tercero.
"""

import re

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import DataError, IntegrityError, transaction
from django.db.models.deletion import ProtectedError

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.errors.errores_tercero import (
    TerceroAlreadyExistsError,
    TerceroCreateError,
    TerceroDeleteError,
    TerceroInUseError,
    TerceroNotFoundError,
    TerceroPermissionError,
    TerceroRequiredFieldError,
    TerceroUpdateError,
    TerceroValidationError,
)
from ewoa.common.models.tercero import (
    Etiqueta,
    Tercero,
    TerceroTelefono,
    TipoDeIdentificacion,
)
from ewoa.common.serializers.tercero import (
    TerceroCreateSerializer,
    TerceroDetailSerializer,
    TerceroSerializer,
)

User = get_user_model()


RE_DIGITS = r"(\d+)"
RE_FIELDS_BEFORE_VALUES = r"\(([^)]+)\)\s+VALUES"
RE_SQL_FIELD = r'"([^"]+)"'
RE_SQL_VALUE = r"'([^']*)'"
RE_VALUES_TUPLE = r"VALUES\s+\(([^)]+)\)"
RE_VARYING = r"varying\((\d+)\)"
LBL_MAXIMO = "máximo"
MSG_AT_MOST = "ensure this value has at most"
MSG_SOLUCION_RELACIONES = (
    "Consulte las facturas, movimientos u otros registros asociados al tercero. "
    "Debe eliminar o modificar estas relaciones antes de eliminar el tercero."
)
MSG_TERCERO_EN_USO = "Tercero está siendo usado, no se permite eliminar"
MSG_VERIFIQUE_DATOS = "Verifique los datos enviados"
SQL_INSERT_INTO = "INSERT INTO"


class TerceroService:
    """
    Servicio para manejar la lógica de negocio de Tercero.
    """

    @staticmethod
    def get_friendly_field_name(field_name: str) -> str:
        """
        Convierte el nombre técnico del campo a un nombre amigable para mostrar al
        usuario.
        """
        friendly_names = {
            "primerNombre": "Primer Nombre",
            "segundoNombre": "Segundo Nombre",
            "apellido": "Apellido",
            "segundoApellido": "Segundo Apellido",
            "nit": "NIT",
            "dv": "Dígito de Verificación",
            "docType": "Tipo de Identificación",
            "descripcion": "Descripción",
            "direccion": "Dirección",
            "contacto": "Contacto",
            "observaciones": "Observaciones",
            "paginaWeb": "Página Web",
            "vendedor": "Vendedor",
            "centroCosto": "Centro de Costo",
            "ciudad": "Ciudad",
            "responsableDeIva": "Responsable de IVA",
            "actividadEconomica": "Actividad Económica",
            "tipoTercero": "Tipo de Tercero",
            "formasDePagoPorDefecto": "Forma de Pago por Defecto",
            "formasDePagoProveedor": "Forma de Pago Proveedor",
            "general": "general",
        }
        return friendly_names.get(field_name, field_name)

    @staticmethod
    def format_serializer_error_message(
        error_msg: str, field_name: str
    ) -> tuple[str, str]:
        """Convierte mensajes de error técnicos en mensajes amigables para el usuario.

        Returns:
            tuple: (mensaje_amigable, solucion)
        """
        error_lower = error_msg.lower()
        friendly_field_name = TerceroService.get_friendly_field_name(field_name)

        # Detectar errores de "objeto no existe" o "clave primaria inválida"
        if (
            "objeto no existe" in error_lower
            or "clave primaria" in error_lower
            or "invalid pk" in error_lower
        ):
            return (
                f"El {friendly_field_name} seleccionado no existe o no está disponible",
                f"Seleccione un {friendly_field_name} válido",
            )

        # Detectar errores de "required" o "obligatorio"
        if "required" in error_lower or "obligatorio" in error_lower:
            return (
                f"El campo {friendly_field_name} es obligatorio",
                f"Proporcione un valor para el campo {friendly_field_name}",
            )

        # Detectar errores de "invalid" o "inválido"
        if "invalid" in error_lower or "inválido" in error_lower:
            return (
                f"El valor proporcionado para {friendly_field_name} no es válido",
                f"Verifique que el valor del campo {friendly_field_name} sea correcto",
            )

        # Si no se puede convertir, devolver el mensaje original pero con el nombre del campo amigable
        return (
            str(error_msg).replace(field_name, friendly_field_name),
            f"Verifique el campo {friendly_field_name}",
        )

    @staticmethod
    def validate_permissions(user, action):
        """
        Validar permisos del usuario para la acción especificada.
        """
        if not user.is_authenticated:
            raise TerceroPermissionError()

        permission_map = {
            "create": "common.add_tercero",
            "read": "common.view_tercero",
            "update": "common.change_tercero",
            "delete": "common.delete_tercero",
        }

        permission = permission_map.get(action)

        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise TerceroPermissionError()

    @staticmethod
    def validate_required_fields(data):
        """
        Validar campos requeridos según las reglas de negocio.
        """
        # Campos obligatorios según la documentación
        required_fields = {
            "identificacion": "identificación",
            "tipo_identificacion": "tipo de identificación",
            "activo": "activo",
        }

        for field, display_name in required_fields.items():
            if field not in data or data[field] is None or data[field] == "":
                raise TerceroRequiredFieldError(campo=display_name)

        # Validar que el tipo de identificación existe
        tipo_identificacion_id = data.get("tipo_identificacion_id")
        if tipo_identificacion_id:
            try:
                tipo_identificacion = TipoDeIdentificacion.objects.get(
                    id=tipo_identificacion_id
                )
                # Si requiere nombre completo, validar nombres y apellidos
                if tipo_identificacion.requiere_nombre_completo:
                    if not data.get("nombre_1") or not data.get("apellido_1"):
                        raise TerceroRequiredFieldError(campo="nombre 1 y apellido 1")
            except TipoDeIdentificacion.DoesNotExist:
                raise TerceroValidationError(
                    campo="tipo_identificacion_id",
                    mensaje="El tipo de identificación no existe",
                )

    @staticmethod
    def validate_unique_identification(identificacion, exclude_id=None):
        """
        Validar que la identificación sea única.
        """
        queryset = Tercero.objects.filter(identificacion=identificacion)
        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)

        if queryset.exists():
            raise TerceroAlreadyExistsError(identificacion=identificacion)

    @staticmethod
    def calculate_verification_digit(identificacion):
        """Calcular el dígito de verificación para la identificación.

        Implementación del algoritmo de dígito de verificación colombiano.
        """
        if not identificacion or not identificacion.isdigit():
            return None

        # Convertir a lista de dígitos
        digits = [int(d) for d in identificacion]

        # Pesos para el cálculo (de derecha a izquierda)
        weights = [3, 7, 13, 17, 19, 23, 29, 37, 41, 43, 47, 53, 59, 67, 71]

        # Aplicar pesos (de derecha a izquierda)
        total = 0
        for i, digit in enumerate(reversed(digits)):
            if i < len(weights):
                total += digit * weights[i]

        # Calcular dígito de verificación
        remainder = total % 11
        if remainder < 2:
            return str(remainder)
        else:
            return str(11 - remainder)

    @staticmethod
    def generate_description(data):
        """
        Generar la descripción según las reglas de negocio.
        """
        tipo_identificacion_id = data.get("tipo_identificacion")

        if not tipo_identificacion_id:
            return ""

        try:
            tipo_identificacion = TipoDeIdentificacion.objects.get(
                id=tipo_identificacion_id
            )

            # Si requiere nombre completo, concatenar nombres y apellidos
            if tipo_identificacion.requiere_nombre_completo:
                apellido_1 = (data.get("apellido_1", "") or "").strip()
                apellido_2 = (data.get("apellido_2", "") or "").strip()
                nombre_1 = (data.get("nombre_1", "") or "").strip()
                nombre_2 = (data.get("nombre_2", "") or "").strip()

                # Construir descripción: nombre 1 + nombre 2 + apellido 1 + apellido 2
                parts = [nombre_1, nombre_2, apellido_1, apellido_2]
                description = " ".join(part for part in parts if part)
                return description
            else:
                # Si no requiere nombre completo, usar la identificación
                return data.get("identificacion", "")

        except TipoDeIdentificacion.DoesNotExist:
            return data.get("identificacion", "")

    @staticmethod
    def apply_default_configuration(data):
        """
        Aplicar valores de configuración por defecto.
        """
        defaults = {
            "activo": True,
            "es_cliente": False,
            "es_proveedor": False,
            "es_declarante": False,
            "naturaleza_juridica": "N",  # Natural por defecto
            "autorretenedor_en_compra": "N",
            "agente_retenedor_en_venta": "N",
        }

        for key, value in defaults.items():
            if key not in data:
                data[key] = value

        # Mapa: todas las jurídicas prenden declarante automáticamente.
        naturaleza = str(data.get("naturaleza_juridica") or "").upper()
        if naturaleza in ("J", "JURIDICA", "JURÍDICA"):
            data["es_declarante"] = True
            data["naturaleza_juridica"] = "J"

        return data

    @staticmethod
    def handle_etiquetas(tercero, etiquetas_data):
        """
        Manejar las etiquetas del tercero.
        """
        if etiquetas_data:
            # Obtener o crear etiquetas
            etiquetas = []
            for etiqueta_nombre in etiquetas_data:
                etiqueta, created = Etiqueta.objects.get_or_create(
                    descripcion=etiqueta_nombre
                )
                etiquetas.append(etiqueta)

            # Asignar etiquetas al tercero
            tercero.etiquetas.set(etiquetas)

    @staticmethod
    def handle_telefonos(tercero, telefonos_data):
        """
        Manejar los teléfonos del tercero.
        """
        from ewoa.common.models.tercero import TerceroTelefono

        if telefonos_data:
            for telefono_data in telefonos_data:
                if telefono_data.get("telefono"):  # Solo crear si tiene teléfono
                    TerceroTelefono.objects.create(
                        tercero=tercero,
                        telefono=telefono_data.get("telefono", ""),
                        etiqueta=telefono_data.get("etiqueta", ""),
                        es_whatsapp=telefono_data.get("es_whatsapp", False),
                    )

    @staticmethod
    def handle_emails(tercero, emails_data):
        """
        Manejar los emails del tercero.
        """
        from ewoa.common.models.tercero import TerceroEmail

        if emails_data:
            for email_data in emails_data:
                if email_data.get("email"):
                    TerceroEmail.objects.create(
                        tercero=tercero,
                        email=email_data.get("email", ""),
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

    @staticmethod
    def handle_operador_crediticio(tercero, operador_data):
        """
        Manejar el operador crediticio del tercero.
        """
        from ewoa.common.models.tercero import TerceroOperadorCrediticio

        if operador_data:
            TerceroOperadorCrediticio.objects.create(
                tercero=tercero,
                es_operador_crediticio=operador_data.get(
                    "es_operador_crediticio", False
                ),
                es_operador_crediticio_predeterminado=operador_data.get(
                    "es_operador_crediticio_predeterminado", False
                ),
                operador_crediticio_asociado_al_tercero_id=operador_data.get(
                    "operador_crediticio_asociado_al_tercero_id"
                ),
            )

    @staticmethod
    def handle_datos(tercero, datos_data):
        """
        Manejar los datos adicionales del tercero.
        """
        from ewoa.common.models.tercero import TerceroDato

        if datos_data:
            for dato_data in datos_data:
                if dato_data.get("dato"):
                    TerceroDato.objects.create(
                        tercero=tercero,
                        dato=dato_data.get("dato", ""),
                        valor_texto=dato_data.get("valor_texto"),
                        valor_numerico=dato_data.get("valor_numerico"),
                        valor_booleano=dato_data.get("valor_booleano"),
                    )

    @staticmethod
    def handle_direcciones_despacho(tercero, direcciones_data):
        """
        Manejar las direcciones de despacho del tercero.
        """
        from ewoa.common.models.tercero import TerceroDireccionDespacho

        if direcciones_data:
            for direccion_data in direcciones_data:
                if direccion_data.get("ciudad_id"):
                    TerceroDireccionDespacho.objects.create(
                        tercero=tercero,
                        numero_direccion=direccion_data.get("numero_direccion", 1),
                        ciudad_id=direccion_data.get("ciudad_id"),
                        direccion=direccion_data.get("direccion", ""),
                        telefono=direccion_data.get("telefono", ""),
                    )

    @staticmethod
    def handle_responsabilidades_dian(tercero, responsabilidades_data):
        """
        Manejar las responsabilidades DIAN del tercero.
        """
        from ewoa.common.models.tercero import (
            DianResponsabilidad,
            TerceroResponsabilidadDian,
        )

        if responsabilidades_data:
            for responsabilidad_id in responsabilidades_data:
                try:
                    responsabilidad = DianResponsabilidad.objects.get(
                        id=responsabilidad_id
                    )
                    TerceroResponsabilidadDian.objects.create(
                        tercero=tercero, responsabilidad=responsabilidad
                    )
                except DianResponsabilidad.DoesNotExist:
                    pass  # Ignorar si no existe la responsabilidad

    @staticmethod
    def handle_tipos_impuesto_dian(tercero, tipos_impuesto_data):
        """
        Manejar los tipos de impuesto DIAN del tercero.
        """
        from ewoa.common.models.tercero import (
            DianTipoDeImpuesto,
            TerceroTipoDeImpuestoDian,
        )

        if tipos_impuesto_data:
            for tipo_impuesto_id in tipos_impuesto_data:
                try:
                    tipo_impuesto = DianTipoDeImpuesto.objects.get(id=tipo_impuesto_id)
                    TerceroTipoDeImpuestoDian.objects.create(
                        tercero=tercero, tipo_de_impuesto=tipo_impuesto
                    )
                except DianTipoDeImpuesto.DoesNotExist:
                    pass  # Ignorar si no existe el tipo de impuesto

    @staticmethod
    def create_tercero(user, serializer):
        """
        Crear un nuevo tercero usando serializer pero manteniendo validaciones
        personalizadas.
        """
        try:
            TerceroService.validate_permissions(user, "create")

            initial_data = serializer.initial_data
            if not initial_data.get("nit") and not initial_data.get("identificacion"):
                raise TerceroRequiredFieldError(campo="identificación")
            if not initial_data.get("docType") and not initial_data.get(
                "tipo_identificacion"
            ):
                raise TerceroRequiredFieldError(campo="tipo de identificación")

            identificacion = initial_data.get("nit") or initial_data.get(
                "identificacion"
            )
            TerceroService.validate_unique_identification(identificacion)

            # Validar serializer
            if not serializer.is_valid():
                # Convertir errores del serializer al formato de TerceroValidationError
                errors_list = []
                for field, error_messages in serializer.errors.items():
                    if isinstance(error_messages, list):
                        for error_msg in error_messages:
                            friendly_message, solution = (
                                TerceroService.format_serializer_error_message(
                                    str(error_msg), field
                                )
                            )
                            errors_list.append(
                                {
                                    "code": "TER_009",
                                    "message": friendly_message,
                                    "solution": solution,
                                    "field": field,
                                }
                            )
                    else:
                        friendly_message, solution = (
                            TerceroService.format_serializer_error_message(
                                str(error_messages), field
                            )
                        )
                        errors_list.append(
                            {
                                "code": "TER_009",
                                "message": friendly_message,
                                "solution": solution,
                                "field": field,
                            }
                        )
                raise TerceroValidationError(errors=errors_list)

            # Crear el tercero usando el serializer
            # Intentar validar el modelo antes de guardar para capturar errores de max_length
            try:
                tercero = serializer.save()
            except (ValidationError, DataError) as model_error:
                # Si es DataError, manejarlo específicamente
                if isinstance(model_error, DataError):
                    error_str = str(model_error)
                    errors_list = []

                    # Mapear nombres de campos del modelo a nombres del frontend
                    field_mapping = {
                        "nombre_1": "primerNombre",
                        "nombre_2": "segundoNombre",
                        "apellido_1": "apellido",
                        "apellido_2": "segundoApellido",
                        "identificacion": "nit",
                        "digito_verificacion": "dv",
                        "tipo_identificacion": "docType",
                        "descripcion": "descripcion",
                        "direccion": "direccion",
                        "contacto": "contacto",
                        "observaciones": "observaciones",
                        "pagina_web": "paginaWeb",
                    }

                    # Campos con max_length=30 en el modelo
                    fields_with_limit_30 = [
                        "nombre_1",
                        "nombre_2",
                        "apellido_1",
                        "apellido_2",
                    ]

                    # Intentar extraer el límite del mensaje de error
                    max_chars = None
                    max_match = re.search(RE_VARYING, error_str)
                    if max_match:
                        max_chars = max_match.group(1)

                    # Intentar identificar el campo problemático
                    frontend_field = "general"

                    # Estrategia 1: Buscar en el serializer los valores que exceden el límite
                    initial_data = (
                        serializer.initial_data
                        if hasattr(serializer, "initial_data")
                        else {}
                    )
                    if (
                        initial_data.get("primerNombre")
                        and len(str(initial_data.get("primerNombre"))) > 30
                    ):
                        frontend_field = "primerNombre"
                        max_chars = max_chars or "30"
                    elif (
                        initial_data.get("segundoNombre")
                        and len(str(initial_data.get("segundoNombre"))) > 30
                    ):
                        frontend_field = "segundoNombre"
                        max_chars = max_chars or "30"
                    elif (
                        initial_data.get("apellido")
                        and len(str(initial_data.get("apellido"))) > 30
                    ):
                        frontend_field = "apellido"
                        max_chars = max_chars or "30"
                    elif (
                        initial_data.get("segundoApellido")
                        and len(str(initial_data.get("segundoApellido"))) > 30
                    ):
                        frontend_field = "segundoApellido"
                        max_chars = max_chars or "30"

                    # Estrategia 2: Buscar en el SQL statement si está disponible
                    if frontend_field == "general" and (
                        SQL_INSERT_INTO in error_str or "UPDATE" in error_str
                    ):
                        fields_match = re.search(RE_FIELDS_BEFORE_VALUES, error_str)
                        if fields_match:
                            fields_str = fields_match.group(1)
                            sql_fields = re.findall(RE_SQL_FIELD, fields_str)

                            values_match = re.search(RE_VALUES_TUPLE, error_str)
                            if values_match:
                                values_str = values_match.group(1)
                                sql_values = re.findall(RE_SQL_VALUE, values_str)

                                if (
                                    sql_fields
                                    and sql_values
                                    and len(sql_fields) == len(sql_values)
                                ):
                                    for i, field_name in enumerate(sql_fields):
                                        if (
                                            field_name in fields_with_limit_30
                                            and i < len(sql_values)
                                        ):
                                            value = sql_values[i]
                                            if len(value) > 30:
                                                frontend_field = field_mapping.get(
                                                    field_name, field_name
                                                )
                                                max_chars = max_chars or "30"
                                                break

                    # Generar mensaje de error amigable
                    friendly_field_name = TerceroService.get_friendly_field_name(
                        frontend_field
                    )
                    if max_chars:
                        friendly_message = f"El campo {friendly_field_name} excede el límite de {max_chars} caracteres"
                        solution = f"Reduzca la longitud del campo {friendly_field_name} a máximo {max_chars} caracteres"
                    else:
                        friendly_message = (
                            f"El campo {friendly_field_name} es demasiado largo"
                        )
                        solution = (
                            f"Reduzca la longitud del campo {friendly_field_name}"
                        )

                    errors_list.append(
                        {
                            "code": "TER_009",
                            "message": friendly_message,
                            "solution": solution,
                            "field": frontend_field,
                        }
                    )
                    raise TerceroValidationError(errors=errors_list)

                # Si es ValidationError, manejarlo normalmente
                errors_list = []
                if hasattr(model_error, "error_dict") and model_error.error_dict:
                    for field, error_messages in model_error.error_dict.items():
                        for error_msg in error_messages:
                            if hasattr(error_msg, "message"):
                                msg = error_msg.message
                            else:
                                msg = str(error_msg)

                            # Mapear nombres de campos del modelo a nombres del frontend
                            field_mapping = {
                                "nombre_1": "primerNombre",
                                "nombre_2": "segundoNombre",
                                "apellido_1": "apellido",
                                "apellido_2": "segundoApellido",
                                "identificacion": "nit",
                                "digito_verificacion": "dv",
                                "tipo_identificacion": "docType",
                            }
                            frontend_field = field_mapping.get(field, field)

                            # Mejorar mensajes de error comunes
                            error_str = str(msg).lower()
                            friendly_field_name = (
                                TerceroService.get_friendly_field_name(frontend_field)
                            )
                            if "max_length" in error_str or MSG_AT_MOST in error_str:
                                # Extraer el número máximo de caracteres del mensaje
                                max_match = re.search(RE_DIGITS, str(msg))
                                max_chars = (
                                    max_match.group(1) if max_match else LBL_MAXIMO
                                )
                                friendly_message = f"El campo {friendly_field_name} excede el límite de {max_chars} caracteres"
                                solution = f"Reduzca la longitud del campo {friendly_field_name} a máximo {max_chars} caracteres"
                            else:
                                friendly_message = str(msg)
                                solution = f"Verifique el campo {friendly_field_name}"

                            errors_list.append(
                                {
                                    "code": "TER_009",
                                    "message": friendly_message,
                                    "solution": solution,
                                    "field": frontend_field,
                                }
                            )
                elif hasattr(model_error, "error_list") and model_error.error_list:
                    # Si es una lista de errores
                    for error_msg in model_error.error_list:
                        if hasattr(error_msg, "message"):
                            msg = error_msg.message
                        else:
                            msg = str(error_msg)
                        errors_list.append(
                            {
                                "code": "TER_009",
                                "message": str(msg),
                                "solution": MSG_VERIFIQUE_DATOS,
                                "field": "general",
                            }
                        )
                else:
                    # Si no tiene error_dict ni error_list, intentar parsear el mensaje
                    error_str = str(model_error)
                    # Intentar extraer el nombre del campo del mensaje de error
                    field_mapping = {
                        "nombre_1": "primerNombre",
                        "nombre_2": "segundoNombre",
                        "apellido_1": "apellido",
                        "apellido_2": "segundoApellido",
                        "identificacion": "nit",
                        "digito_verificacion": "dv",
                        "tipo_identificacion": "docType",
                    }
                    frontend_field = "general"
                    for model_field, front_field in field_mapping.items():
                        if model_field in error_str.lower():
                            frontend_field = front_field
                            break

                    errors_list.append(
                        {
                            "code": "TER_009",
                            "message": error_str,
                            "solution": (
                                f"Verifique el campo {frontend_field}"
                                if frontend_field != "general"
                                else MSG_VERIFIQUE_DATOS
                            ),
                            "field": frontend_field,
                        }
                    )
                raise TerceroValidationError(errors=errors_list)

            # Serializar la respuesta
            response_serializer = TerceroDetailSerializer(tercero)
            response_data = response_serializer.data

            return {
                "message": "Tercero creado exitosamente",
                "data": response_data,
            }

        except IntegrityError as e:
            error_str = str(e)
            if "identificacion" in error_str and "unique" in error_str.lower():
                identificacion = serializer.initial_data.get(
                    "nit"
                ) or serializer.initial_data.get("identificacion", "")
                raise TerceroAlreadyExistsError(identificacion=identificacion)
            raise TerceroCreateError(
                mensaje="No se pudo crear el tercero: un dato único ya está en uso (NIT, correo o teléfono)",
                solucion="Verifique que el NIT, correo electrónico y teléfono no estén ya registrados en otro tercero de esta empresa.",
            )
        except ValidationError as e:
            # Capturar errores de validación de Django (modelo) que no se capturaron en el try interno
            errors_list = []
            if hasattr(e, "error_dict") and e.error_dict:
                for field, error_messages in e.error_dict.items():
                    for error_msg in error_messages:
                        if hasattr(error_msg, "message"):
                            msg = error_msg.message
                        else:
                            msg = str(error_msg)

                        # Mapear nombres de campos del modelo a nombres del frontend
                        field_mapping = {
                            "nombre_1": "primerNombre",
                            "nombre_2": "segundoNombre",
                            "apellido_1": "apellido",
                            "apellido_2": "segundoApellido",
                            "identificacion": "nit",
                            "digito_verificacion": "dv",
                            "tipo_identificacion": "docType",
                        }
                        frontend_field = field_mapping.get(field, field)

                        # Mejorar mensajes de error comunes
                        error_str = str(msg).lower()
                        if "max_length" in error_str or MSG_AT_MOST in error_str:
                            # Extraer el número máximo de caracteres del mensaje
                            max_match = re.search(RE_DIGITS, str(msg))
                            max_chars = max_match.group(1) if max_match else LBL_MAXIMO
                            friendly_field_name = (
                                TerceroService.get_friendly_field_name(frontend_field)
                            )
                            friendly_message = f"El campo {friendly_field_name} excede el límite de {max_chars} caracteres"
                            solution = f"Reduzca la longitud del campo {friendly_field_name} a máximo {max_chars} caracteres"
                        else:
                            friendly_message = str(msg)
                            friendly_field_name = (
                                TerceroService.get_friendly_field_name(frontend_field)
                            )
                            solution = f"Verifique el campo {friendly_field_name}"

                        errors_list.append(
                            {
                                "code": "TER_009",
                                "message": friendly_message,
                                "solution": solution,
                                "field": frontend_field,
                            }
                        )
            elif hasattr(e, "error_list") and e.error_list:
                # Si es una lista de errores
                for error_msg in e.error_list:
                    if hasattr(error_msg, "message"):
                        msg = error_msg.message
                    else:
                        msg = str(error_msg)
                    errors_list.append(
                        {
                            "code": "TER_009",
                            "message": str(msg),
                            "solution": MSG_VERIFIQUE_DATOS,
                            "field": "general",
                        }
                    )
            else:
                # Si no tiene error_dict ni error_list, intentar parsear el mensaje
                error_str = str(e)
                # Intentar extraer el nombre del campo del mensaje de error
                field_mapping = {
                    "nombre_1": "primerNombre",
                    "nombre_2": "segundoNombre",
                    "apellido_1": "apellido",
                    "apellido_2": "segundoApellido",
                    "identificacion": "nit",
                    "digito_verificacion": "dv",
                    "tipo_identificacion": "docType",
                }
                frontend_field = "general"
                for model_field, front_field in field_mapping.items():
                    if model_field in error_str.lower():
                        frontend_field = front_field
                        break

                errors_list.append(
                    {
                        "code": "TER_009",
                        "message": error_str,
                        "solution": (
                            f"Verifique el campo {frontend_field}"
                            if frontend_field != "general"
                            else MSG_VERIFIQUE_DATOS
                        ),
                        "field": frontend_field,
                    }
                )
            raise TerceroValidationError(errors=errors_list)
        except DataError as e:
            # Capturar errores de PostgreSQL cuando un valor excede el límite de la base de datos
            # Ejemplo: "value too long for type character varying(30)"
            error_str = str(e)
            errors_list = []

            # Mapear nombres de campos del modelo a nombres del frontend
            # Incluir también los campos con max_length=30 que son los más probables de causar este error
            field_mapping = {
                "nombre_1": "primerNombre",
                "nombre_2": "segundoNombre",
                "apellido_1": "apellido",
                "apellido_2": "segundoApellido",
                "identificacion": "nit",
                "digito_verificacion": "dv",
                "tipo_identificacion": "docType",
                "descripcion": "descripcion",
                "direccion": "direccion",
                "contacto": "contacto",
                "observaciones": "observaciones",
                "pagina_web": "paginaWeb",
            }

            # Campos con max_length=30 en el modelo (los más probables de causar este error)
            fields_with_limit_30 = ["nombre_1", "nombre_2", "apellido_1", "apellido_2"]

            # Intentar extraer el límite del mensaje de error
            max_chars = None
            max_match = re.search(RE_VARYING, error_str)
            if max_match:
                max_chars = max_match.group(1)

            # Intentar identificar el campo problemático
            frontend_field = "general"

            # Estrategia 1: Buscar en el SQL statement los campos con límite 30 y verificar sus valores
            # El SQL tiene formato: INSERT INTO ... ("nombre_1", "nombre_2", ...) VALUES (..., 'valor1', 'valor2', ...)
            if SQL_INSERT_INTO in error_str or "UPDATE" in error_str:
                # Extraer la lista de campos del SQL
                fields_match = re.search(RE_FIELDS_BEFORE_VALUES, error_str)
                if fields_match:
                    fields_str = fields_match.group(1)
                    # Extraer nombres de campos entre comillas
                    sql_fields = re.findall(RE_SQL_FIELD, fields_str)

                    # Extraer los valores del SQL
                    values_match = re.search(RE_VALUES_TUPLE, error_str)
                    if values_match:
                        values_str = values_match.group(1)
                        # Extraer valores (pueden estar entre comillas simples o ser NULL, números, etc.)
                        # Buscar valores de texto entre comillas simples
                        sql_values = re.findall(RE_SQL_VALUE, values_str)

                        # Si tenemos campos y valores, buscar cuál campo con límite 30 tiene un valor que excede
                        if (
                            sql_fields
                            and sql_values
                            and len(sql_fields) == len(sql_values)
                        ):
                            for i, field_name in enumerate(sql_fields):
                                if field_name in fields_with_limit_30 and i < len(
                                    sql_values
                                ):
                                    value = sql_values[i]
                                    if len(value) > 30:
                                        frontend_field = field_mapping.get(
                                            field_name, field_name
                                        )
                                        max_chars = max_chars or "30"
                                        break

            # Estrategia 2: Si no encontramos el campo, buscar por nombre en el mensaje
            if frontend_field == "general":
                for model_field, front_field in field_mapping.items():
                    if (
                        f'"{model_field}"' in error_str
                        or f"'{model_field}'" in error_str
                    ):
                        frontend_field = front_field
                        break

            # Estrategia 3: Buscar en el serializer los valores que exceden el límite
            if frontend_field == "general":
                initial_data = (
                    serializer.initial_data
                    if hasattr(serializer, "initial_data")
                    else {}
                )
                # Verificar campos con límite 30
                if (
                    initial_data.get("primerNombre")
                    and len(str(initial_data.get("primerNombre"))) > 30
                ):
                    frontend_field = "primerNombre"
                    max_chars = max_chars or "30"
                elif (
                    initial_data.get("segundoNombre")
                    and len(str(initial_data.get("segundoNombre"))) > 30
                ):
                    frontend_field = "segundoNombre"
                    max_chars = max_chars or "30"
                elif (
                    initial_data.get("apellido")
                    and len(str(initial_data.get("apellido"))) > 30
                ):
                    frontend_field = "apellido"
                    max_chars = max_chars or "30"
                elif (
                    initial_data.get("segundoApellido")
                    and len(str(initial_data.get("segundoApellido"))) > 30
                ):
                    frontend_field = "segundoApellido"
                    max_chars = max_chars or "30"

            # Generar mensaje de error amigable
            friendly_field_name = TerceroService.get_friendly_field_name(frontend_field)
            if max_chars:
                friendly_message = f"El campo {friendly_field_name} excede el límite de {max_chars} caracteres"
                solution = f"Reduzca la longitud del campo {friendly_field_name} a máximo {max_chars} caracteres"
            else:
                friendly_message = f"El campo {friendly_field_name} es demasiado largo"
                solution = f"Reduzca la longitud del campo {friendly_field_name}"

            errors_list.append(
                {
                    "code": "TER_009",
                    "message": friendly_message,
                    "solution": solution,
                    "field": frontend_field,
                }
            )
            raise TerceroValidationError(errors=errors_list)
        except (
            TerceroPermissionError,
            TerceroRequiredFieldError,
            TerceroAlreadyExistsError,
            TerceroValidationError,
        ):
            raise
        except Exception as e:
            # Propagar errores tipados del serializer (p. ej. email/NIT duplicado)
            from ewoa.common.serializers.tercero import (
                TerceroError as SerializerTerceroError,
            )

            if isinstance(e, SerializerTerceroError):
                raise
            # Si es DataError, manejarlo aquí también como fallback
            if isinstance(e, DataError):
                error_str = str(e)
                errors_list = []

                # Mapear nombres de campos del modelo a nombres del frontend
                field_mapping = {
                    "nombre_1": "primerNombre",
                    "nombre_2": "segundoNombre",
                    "apellido_1": "apellido",
                    "apellido_2": "segundoApellido",
                    "identificacion": "nit",
                    "digito_verificacion": "dv",
                    "tipo_identificacion": "docType",
                    "descripcion": "descripcion",
                    "direccion": "direccion",
                    "contacto": "contacto",
                    "observaciones": "observaciones",
                    "pagina_web": "paginaWeb",
                }

                # Campos con max_length=30 en el modelo
                fields_with_limit_30 = [
                    "nombre_1",
                    "nombre_2",
                    "apellido_1",
                    "apellido_2",
                ]

                # Intentar extraer el límite del mensaje de error
                max_chars = None
                max_match = re.search(RE_VARYING, error_str)
                if max_match:
                    max_chars = max_match.group(1)

                # Intentar identificar el campo problemático
                frontend_field = "general"

                # Buscar en el serializer los valores que exceden el límite
                initial_data = (
                    serializer.initial_data
                    if hasattr(serializer, "initial_data")
                    else {}
                )
                if (
                    initial_data.get("primerNombre")
                    and len(str(initial_data.get("primerNombre"))) > 30
                ):
                    frontend_field = "primerNombre"
                    max_chars = max_chars or "30"
                elif (
                    initial_data.get("segundoNombre")
                    and len(str(initial_data.get("segundoNombre"))) > 30
                ):
                    frontend_field = "segundoNombre"
                    max_chars = max_chars or "30"
                elif (
                    initial_data.get("apellido")
                    and len(str(initial_data.get("apellido"))) > 30
                ):
                    frontend_field = "apellido"
                    max_chars = max_chars or "30"
                elif (
                    initial_data.get("segundoApellido")
                    and len(str(initial_data.get("segundoApellido"))) > 30
                ):
                    frontend_field = "segundoApellido"
                    max_chars = max_chars or "30"

                # Generar mensaje de error amigable
                friendly_field_name = TerceroService.get_friendly_field_name(
                    frontend_field
                )
                if max_chars:
                    friendly_message = f"El campo {friendly_field_name} excede el límite de {max_chars} caracteres"
                    solution = f"Reduzca la longitud del campo {friendly_field_name} a máximo {max_chars} caracteres"
                else:
                    friendly_message = (
                        f"El campo {friendly_field_name} es demasiado largo"
                    )
                    solution = f"Reduzca la longitud del campo {friendly_field_name}"

                errors_list.append(
                    {
                        "code": "TER_009",
                        "message": friendly_message,
                        "solution": solution,
                        "field": frontend_field,
                    }
                )
                raise TerceroValidationError(errors=errors_list)

            raise TerceroCreateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def update_tercero(user, tercero_id, serializer):
        """
        Actualizar un tercero existente usando serializer pero manteniendo validaciones
        personalizadas.
        """
        try:
            TerceroService.validate_permissions(user, "update")

            try:
                tercero = Tercero.objects.get(id=tercero_id)
            except Tercero.DoesNotExist:
                raise TerceroNotFoundError()

            initial_data = serializer.initial_data
            identificacion = initial_data.get("nit") or initial_data.get(
                "identificacion"
            )
            if identificacion:
                TerceroService.validate_unique_identification(
                    identificacion, exclude_id=tercero_id
                )

            # Validar serializer
            if not serializer.is_valid():
                # Convertir errores del serializer al formato de TerceroValidationError
                errors_list = []
                for field, error_messages in serializer.errors.items():
                    if isinstance(error_messages, list):
                        for error_msg in error_messages:
                            friendly_message, solution = (
                                TerceroService.format_serializer_error_message(
                                    str(error_msg), field
                                )
                            )
                            errors_list.append(
                                {
                                    "code": "TER_009",
                                    "message": friendly_message,
                                    "solution": solution,
                                    "field": field,
                                }
                            )
                    else:
                        friendly_message, solution = (
                            TerceroService.format_serializer_error_message(
                                str(error_messages), field
                            )
                        )
                        errors_list.append(
                            {
                                "code": "TER_009",
                                "message": friendly_message,
                                "solution": solution,
                                "field": field,
                            }
                        )
                raise TerceroValidationError(errors=errors_list)

            # Actualizar el tercero usando el serializer
            # Intentar validar el modelo antes de guardar para capturar errores de max_length
            try:
                tercero_actualizado = serializer.save()
            except (ValidationError, DataError) as model_error:
                # Si es DataError, manejarlo específicamente
                if isinstance(model_error, DataError):
                    error_str = str(model_error)
                    errors_list = []

                    # Mapear nombres de campos del modelo a nombres del frontend
                    field_mapping = {
                        "nombre_1": "primerNombre",
                        "nombre_2": "segundoNombre",
                        "apellido_1": "apellido",
                        "apellido_2": "segundoApellido",
                        "identificacion": "nit",
                        "digito_verificacion": "dv",
                        "tipo_identificacion": "docType",
                        "descripcion": "descripcion",
                        "direccion": "direccion",
                        "contacto": "contacto",
                        "observaciones": "observaciones",
                        "pagina_web": "paginaWeb",
                    }

                    # Campos con max_length=30 en el modelo
                    fields_with_limit_30 = [
                        "nombre_1",
                        "nombre_2",
                        "apellido_1",
                        "apellido_2",
                    ]

                    # Intentar extraer el límite del mensaje de error
                    max_chars = None
                    max_match = re.search(RE_VARYING, error_str)
                    if max_match:
                        max_chars = max_match.group(1)

                    # Intentar identificar el campo problemático
                    frontend_field = "general"

                    # Estrategia 1: Buscar en el serializer los valores que exceden el límite
                    initial_data = (
                        serializer.initial_data
                        if hasattr(serializer, "initial_data")
                        else {}
                    )
                    if (
                        initial_data.get("primerNombre")
                        and len(str(initial_data.get("primerNombre"))) > 30
                    ):
                        frontend_field = "primerNombre"
                        max_chars = max_chars or "30"
                    elif (
                        initial_data.get("segundoNombre")
                        and len(str(initial_data.get("segundoNombre"))) > 30
                    ):
                        frontend_field = "segundoNombre"
                        max_chars = max_chars or "30"
                    elif (
                        initial_data.get("apellido")
                        and len(str(initial_data.get("apellido"))) > 30
                    ):
                        frontend_field = "apellido"
                        max_chars = max_chars or "30"
                    elif (
                        initial_data.get("segundoApellido")
                        and len(str(initial_data.get("segundoApellido"))) > 30
                    ):
                        frontend_field = "segundoApellido"
                        max_chars = max_chars or "30"

                    # Estrategia 2: Buscar en el SQL statement si está disponible
                    if frontend_field == "general" and (
                        "UPDATE" in error_str or SQL_INSERT_INTO in error_str
                    ):
                        # Para UPDATE: buscar SET "campo" = 'valor'
                        if "UPDATE" in error_str:
                            set_match = re.search(
                                r'SET\s+"([^"]+)"\s*=\s*\'([^\']*)\'', error_str
                            )
                            if set_match:
                                field_name = set_match.group(1)
                                value = set_match.group(2)
                                if (
                                    field_name in fields_with_limit_30
                                    and len(value) > 30
                                ):
                                    frontend_field = field_mapping.get(
                                        field_name, field_name
                                    )
                                    max_chars = max_chars or "30"

                        # Para INSERT: extraer campos y valores
                        if frontend_field == "general" and SQL_INSERT_INTO in error_str:
                            fields_match = re.search(RE_FIELDS_BEFORE_VALUES, error_str)
                            if fields_match:
                                fields_str = fields_match.group(1)
                                sql_fields = re.findall(RE_SQL_FIELD, fields_str)

                                values_match = re.search(RE_VALUES_TUPLE, error_str)
                                if values_match:
                                    values_str = values_match.group(1)
                                    sql_values = re.findall(RE_SQL_VALUE, values_str)

                                    if (
                                        sql_fields
                                        and sql_values
                                        and len(sql_fields) == len(sql_values)
                                    ):
                                        for i, field_name in enumerate(sql_fields):
                                            if (
                                                field_name in fields_with_limit_30
                                                and i < len(sql_values)
                                            ):
                                                value = sql_values[i]
                                                if len(value) > 30:
                                                    frontend_field = field_mapping.get(
                                                        field_name, field_name
                                                    )
                                                    max_chars = max_chars or "30"
                                                    break

                    # Generar mensaje de error amigable
                    friendly_field_name = TerceroService.get_friendly_field_name(
                        frontend_field
                    )
                    if max_chars:
                        friendly_message = f"El campo {friendly_field_name} excede el límite de {max_chars} caracteres"
                        solution = f"Reduzca la longitud del campo {friendly_field_name} a máximo {max_chars} caracteres"
                    else:
                        friendly_message = (
                            f"El campo {friendly_field_name} es demasiado largo"
                        )
                        solution = (
                            f"Reduzca la longitud del campo {friendly_field_name}"
                        )

                    errors_list.append(
                        {
                            "code": "TER_009",
                            "message": friendly_message,
                            "solution": solution,
                            "field": frontend_field,
                        }
                    )
                    raise TerceroValidationError(errors=errors_list)

                # Si es ValidationError, manejarlo normalmente
                # Capturar errores de validación del modelo (max_length, etc.)
                errors_list = []
                if hasattr(model_error, "error_dict") and model_error.error_dict:
                    for field, error_messages in model_error.error_dict.items():
                        for error_msg in error_messages:
                            if hasattr(error_msg, "message"):
                                msg = error_msg.message
                            else:
                                msg = str(error_msg)

                            # Mapear nombres de campos del modelo a nombres del frontend
                            field_mapping = {
                                "nombre_1": "primerNombre",
                                "nombre_2": "segundoNombre",
                                "apellido_1": "apellido",
                                "apellido_2": "segundoApellido",
                                "identificacion": "nit",
                                "digito_verificacion": "dv",
                                "tipo_identificacion": "docType",
                            }
                            frontend_field = field_mapping.get(field, field)

                            # Mejorar mensajes de error comunes
                            error_str = str(msg).lower()
                            friendly_field_name = (
                                TerceroService.get_friendly_field_name(frontend_field)
                            )
                            if "max_length" in error_str or MSG_AT_MOST in error_str:
                                # Extraer el número máximo de caracteres del mensaje
                                max_match = re.search(RE_DIGITS, str(msg))
                                max_chars = (
                                    max_match.group(1) if max_match else LBL_MAXIMO
                                )
                                friendly_message = f"El campo {friendly_field_name} excede el límite de {max_chars} caracteres"
                                solution = f"Reduzca la longitud del campo {friendly_field_name} a máximo {max_chars} caracteres"
                            else:
                                friendly_message = str(msg)
                                solution = f"Verifique el campo {friendly_field_name}"

                            errors_list.append(
                                {
                                    "code": "TER_009",
                                    "message": friendly_message,
                                    "solution": solution,
                                    "field": frontend_field,
                                }
                            )
                elif hasattr(model_error, "error_list") and model_error.error_list:
                    # Si es una lista de errores
                    for error_msg in model_error.error_list:
                        if hasattr(error_msg, "message"):
                            msg = error_msg.message
                        else:
                            msg = str(error_msg)
                        errors_list.append(
                            {
                                "code": "TER_009",
                                "message": str(msg),
                                "solution": MSG_VERIFIQUE_DATOS,
                                "field": "general",
                            }
                        )
                else:
                    # Si no tiene error_dict ni error_list, intentar parsear el mensaje
                    error_str = str(model_error)
                    # Intentar extraer el nombre del campo del mensaje de error
                    field_mapping = {
                        "nombre_1": "primerNombre",
                        "nombre_2": "segundoNombre",
                        "apellido_1": "apellido",
                        "apellido_2": "segundoApellido",
                        "identificacion": "nit",
                        "digito_verificacion": "dv",
                        "tipo_identificacion": "docType",
                    }
                    frontend_field = "general"
                    for model_field, front_field in field_mapping.items():
                        if model_field in error_str.lower():
                            frontend_field = front_field
                            break

                    errors_list.append(
                        {
                            "code": "TER_009",
                            "message": error_str,
                            "solution": (
                                f"Verifique el campo {frontend_field}"
                                if frontend_field != "general"
                                else MSG_VERIFIQUE_DATOS
                            ),
                            "field": frontend_field,
                        }
                    )
                raise TerceroValidationError(errors=errors_list)

            # Serializar la respuesta
            response_serializer = TerceroDetailSerializer(tercero_actualizado)
            response_data = response_serializer.data

            return {
                "message": "Tercero actualizado exitosamente",
                "data": response_data,
            }

        except IntegrityError as e:
            error_str = str(e)
            if "identificacion" in error_str and "unique" in error_str.lower():
                identificacion = serializer.initial_data.get(
                    "nit"
                ) or serializer.initial_data.get("identificacion", "")
                raise TerceroAlreadyExistsError(identificacion=identificacion)
            raise TerceroUpdateError(
                mensaje="Error de integridad al actualizar el tercero",
                solucion="Verifique que los datos sean únicos y válidos",
            )
        except ValidationError as e:
            # Capturar errores de validación de Django (modelo) que no se capturaron en el try interno
            errors_list = []
            if hasattr(e, "error_dict") and e.error_dict:
                for field, error_messages in e.error_dict.items():
                    for error_msg in error_messages:
                        if hasattr(error_msg, "message"):
                            msg = error_msg.message
                        else:
                            msg = str(error_msg)

                        # Mapear nombres de campos del modelo a nombres del frontend
                        field_mapping = {
                            "nombre_1": "primerNombre",
                            "nombre_2": "segundoNombre",
                            "apellido_1": "apellido",
                            "apellido_2": "segundoApellido",
                            "identificacion": "nit",
                            "digito_verificacion": "dv",
                            "tipo_identificacion": "docType",
                        }
                        frontend_field = field_mapping.get(field, field)

                        # Mejorar mensajes de error comunes
                        error_str = str(msg).lower()
                        if "max_length" in error_str or MSG_AT_MOST in error_str:
                            # Extraer el número máximo de caracteres del mensaje
                            max_match = re.search(RE_DIGITS, str(msg))
                            max_chars = max_match.group(1) if max_match else LBL_MAXIMO
                            friendly_field_name = (
                                TerceroService.get_friendly_field_name(frontend_field)
                            )
                            friendly_message = f"El campo {friendly_field_name} excede el límite de {max_chars} caracteres"
                            solution = f"Reduzca la longitud del campo {friendly_field_name} a máximo {max_chars} caracteres"
                        else:
                            friendly_message = str(msg)
                            friendly_field_name = (
                                TerceroService.get_friendly_field_name(frontend_field)
                            )
                            solution = f"Verifique el campo {friendly_field_name}"

                        errors_list.append(
                            {
                                "code": "TER_009",
                                "message": friendly_message,
                                "solution": solution,
                                "field": frontend_field,
                            }
                        )
            elif hasattr(e, "error_list") and e.error_list:
                # Si es una lista de errores
                for error_msg in e.error_list:
                    if hasattr(error_msg, "message"):
                        msg = error_msg.message
                    else:
                        msg = str(error_msg)
                    errors_list.append(
                        {
                            "code": "TER_009",
                            "message": str(msg),
                            "solution": MSG_VERIFIQUE_DATOS,
                            "field": "general",
                        }
                    )
            else:
                # Si no tiene error_dict ni error_list, intentar parsear el mensaje
                error_str = str(e)
                # Intentar extraer el nombre del campo del mensaje de error
                field_mapping = {
                    "nombre_1": "primerNombre",
                    "nombre_2": "segundoNombre",
                    "apellido_1": "apellido",
                    "apellido_2": "segundoApellido",
                    "identificacion": "nit",
                    "digito_verificacion": "dv",
                    "tipo_identificacion": "docType",
                }
                frontend_field = "general"
                for model_field, front_field in field_mapping.items():
                    if model_field in error_str.lower():
                        frontend_field = front_field
                        break

                errors_list.append(
                    {
                        "code": "TER_009",
                        "message": error_str,
                        "solution": (
                            f"Verifique el campo {frontend_field}"
                            if frontend_field != "general"
                            else MSG_VERIFIQUE_DATOS
                        ),
                        "field": frontend_field,
                    }
                )
            raise TerceroValidationError(errors=errors_list)
        except DataError as e:
            # Capturar errores de PostgreSQL cuando un valor excede el límite de la base de datos
            # Ejemplo: "value too long for type character varying(30)"
            error_str = str(e)
            errors_list = []

            # Mapear nombres de campos del modelo a nombres del frontend
            # Incluir también los campos con max_length=30 que son los más probables de causar este error
            field_mapping = {
                "nombre_1": "primerNombre",
                "nombre_2": "segundoNombre",
                "apellido_1": "apellido",
                "apellido_2": "segundoApellido",
                "identificacion": "nit",
                "digito_verificacion": "dv",
                "tipo_identificacion": "docType",
                "descripcion": "descripcion",
                "direccion": "direccion",
                "contacto": "contacto",
                "observaciones": "observaciones",
                "pagina_web": "paginaWeb",
            }

            # Campos con max_length=30 en el modelo (los más probables de causar este error)
            fields_with_limit_30 = ["nombre_1", "nombre_2", "apellido_1", "apellido_2"]

            # Intentar extraer el límite del mensaje de error
            max_chars = None
            max_match = re.search(RE_VARYING, error_str)
            if max_match:
                max_chars = max_match.group(1)

            # Intentar identificar el campo problemático
            frontend_field = "general"

            # Estrategia 1: Buscar en el SQL statement los campos con límite 30 y verificar sus valores
            # El SQL tiene formato: UPDATE ... SET "nombre_1" = 'valor' ... o INSERT INTO ... ("nombre_1", ...) VALUES (..., 'valor', ...)
            if SQL_INSERT_INTO in error_str or "UPDATE" in error_str:
                # Para UPDATE: buscar SET "campo" = 'valor'
                if "UPDATE" in error_str:
                    set_match = re.search(
                        r'SET\s+"([^"]+)"\s*=\s*\'([^\']*)\'', error_str
                    )
                    if set_match:
                        field_name = set_match.group(1)
                        value = set_match.group(2)
                        if field_name in fields_with_limit_30 and len(value) > 30:
                            frontend_field = field_mapping.get(field_name, field_name)
                            max_chars = max_chars or "30"

                # Para INSERT: extraer campos y valores
                if frontend_field == "general" and SQL_INSERT_INTO in error_str:
                    fields_match = re.search(RE_FIELDS_BEFORE_VALUES, error_str)
                    if fields_match:
                        fields_str = fields_match.group(1)
                        sql_fields = re.findall(RE_SQL_FIELD, fields_str)

                        values_match = re.search(RE_VALUES_TUPLE, error_str)
                        if values_match:
                            values_str = values_match.group(1)
                            sql_values = re.findall(RE_SQL_VALUE, values_str)

                            if (
                                sql_fields
                                and sql_values
                                and len(sql_fields) == len(sql_values)
                            ):
                                for i, field_name in enumerate(sql_fields):
                                    if field_name in fields_with_limit_30 and i < len(
                                        sql_values
                                    ):
                                        value = sql_values[i]
                                        if len(value) > 30:
                                            frontend_field = field_mapping.get(
                                                field_name, field_name
                                            )
                                            max_chars = max_chars or "30"
                                            break

            # Estrategia 2: Si no encontramos el campo, buscar por nombre en el mensaje
            if frontend_field == "general":
                for model_field, front_field in field_mapping.items():
                    if (
                        f'"{model_field}"' in error_str
                        or f"'{model_field}'" in error_str
                    ):
                        frontend_field = front_field
                        break

            # Estrategia 3: Buscar en el serializer los valores que exceden el límite
            if frontend_field == "general":
                initial_data = (
                    serializer.initial_data
                    if hasattr(serializer, "initial_data")
                    else {}
                )
                # Verificar campos con límite 30
                if (
                    initial_data.get("primerNombre")
                    and len(str(initial_data.get("primerNombre"))) > 30
                ):
                    frontend_field = "primerNombre"
                    max_chars = max_chars or "30"
                elif (
                    initial_data.get("segundoNombre")
                    and len(str(initial_data.get("segundoNombre"))) > 30
                ):
                    frontend_field = "segundoNombre"
                    max_chars = max_chars or "30"
                elif (
                    initial_data.get("apellido")
                    and len(str(initial_data.get("apellido"))) > 30
                ):
                    frontend_field = "apellido"
                    max_chars = max_chars or "30"
                elif (
                    initial_data.get("segundoApellido")
                    and len(str(initial_data.get("segundoApellido"))) > 30
                ):
                    frontend_field = "segundoApellido"
                    max_chars = max_chars or "30"

            # Generar mensaje de error amigable
            friendly_field_name = TerceroService.get_friendly_field_name(frontend_field)
            if max_chars:
                friendly_message = f"El campo {friendly_field_name} excede el límite de {max_chars} caracteres"
                solution = f"Reduzca la longitud del campo {friendly_field_name} a máximo {max_chars} caracteres"
            else:
                friendly_message = f"El campo {friendly_field_name} es demasiado largo"
                solution = f"Reduzca la longitud del campo {friendly_field_name}"

            errors_list.append(
                {
                    "code": "TER_009",
                    "message": friendly_message,
                    "solution": solution,
                    "field": frontend_field,
                }
            )
            raise TerceroValidationError(errors=errors_list)
        except (
            TerceroPermissionError,
            TerceroRequiredFieldError,
            TerceroAlreadyExistsError,
            TerceroValidationError,
            TerceroNotFoundError,
        ):
            raise
        except Exception as e:
            import traceback

            error_traceback = traceback.format_exc()
            print(f"Error en update_tercero: {type(e).__name__}: {str(e)}")
            print(f"Traceback: {error_traceback}")

            # Si es DataError, manejarlo aquí también como fallback
            if isinstance(e, DataError):
                error_str = str(e)
                errors_list = []

                # Mapear nombres de campos del modelo a nombres del frontend
                field_mapping = {
                    "nombre_1": "primerNombre",
                    "nombre_2": "segundoNombre",
                    "apellido_1": "apellido",
                    "apellido_2": "segundoApellido",
                    "identificacion": "nit",
                    "digito_verificacion": "dv",
                    "tipo_identificacion": "docType",
                    "descripcion": "descripcion",
                    "direccion": "direccion",
                    "contacto": "contacto",
                    "observaciones": "observaciones",
                    "pagina_web": "paginaWeb",
                }

                # Campos con max_length=30 en el modelo
                fields_with_limit_30 = [
                    "nombre_1",
                    "nombre_2",
                    "apellido_1",
                    "apellido_2",
                ]

                # Intentar extraer el límite del mensaje de error
                max_chars = None
                max_match = re.search(RE_VARYING, error_str)
                if max_match:
                    max_chars = max_match.group(1)

                # Intentar identificar el campo problemático
                frontend_field = "general"

                # Buscar en el serializer los valores que exceden el límite
                initial_data = (
                    serializer.initial_data
                    if hasattr(serializer, "initial_data")
                    else {}
                )
                if (
                    initial_data.get("primerNombre")
                    and len(str(initial_data.get("primerNombre"))) > 30
                ):
                    frontend_field = "primerNombre"
                    max_chars = max_chars or "30"
                elif (
                    initial_data.get("segundoNombre")
                    and len(str(initial_data.get("segundoNombre"))) > 30
                ):
                    frontend_field = "segundoNombre"
                    max_chars = max_chars or "30"
                elif (
                    initial_data.get("apellido")
                    and len(str(initial_data.get("apellido"))) > 30
                ):
                    frontend_field = "apellido"
                    max_chars = max_chars or "30"
                elif (
                    initial_data.get("segundoApellido")
                    and len(str(initial_data.get("segundoApellido"))) > 30
                ):
                    frontend_field = "segundoApellido"
                    max_chars = max_chars or "30"

                # Generar mensaje de error amigable
                friendly_field_name = TerceroService.get_friendly_field_name(
                    frontend_field
                )
                if max_chars:
                    friendly_message = f"El campo {friendly_field_name} excede el límite de {max_chars} caracteres"
                    solution = f"Reduzca la longitud del campo {friendly_field_name} a máximo {max_chars} caracteres"
                else:
                    friendly_message = (
                        f"El campo {friendly_field_name} es demasiado largo"
                    )
                    solution = f"Reduzca la longitud del campo {friendly_field_name}"

                errors_list.append(
                    {
                        "code": "TER_009",
                        "message": friendly_message,
                        "solution": solution,
                        "field": frontend_field,
                    }
                )
                raise TerceroValidationError(errors=errors_list)

            raise TerceroUpdateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def _extraer_mensaje_error_legible(error_message, error_type, error_details):
        """
        Extrae un mensaje legible del error, especialmente para IntegrityError
        relacionados con claves foráneas restringidas.
        """
        import re

        print(f"[DEBUG _extraer_mensaje_error_legible] Entrada:")
        print(f"  - error_message: {error_message}")
        print(f"  - error_type: {error_type}")
        print(f"  - error_details: {error_details}")
        # Obtener el error completo para análisis
        full_error = ""
        if error_details and isinstance(error_details, dict):
            full_error = error_details.get("full_error", "")
            # Si no hay full_error, intentar con error_message del error_details
            if not full_error:
                full_error = error_details.get("error_message", "")

        # Si no hay full_error en error_details, usar el error_message directamente
        if not full_error:
            full_error = error_message

        print(f"[DEBUG _extraer_mensaje_error_legible] full_error final: {full_error}")

        # Si es un IntegrityError, procesar según el tipo
        if error_type == "IntegrityError":
            print(f"[DEBUG _extraer_mensaje_error_legible] Procesando IntegrityError")

            # 1. Verificar si es un error de duplicate key (constraint único)
            duplicate_pattern = (
                r'duplicate key value violates unique constraint "([^"]+)"'
            )
            duplicate_match = re.search(duplicate_pattern, full_error)

            if duplicate_match:
                constraint_name = duplicate_match.group(1)
                print(
                    f"[DEBUG _extraer_mensaje_error_legible] Duplicate key detectado: {constraint_name}"
                )

                # Extraer el campo y valor del DETAIL
                detail_pattern = r"DETAIL:\s+Key \(([^)]+)\)=\(([^)]+)\) already exists"
                detail_match = re.search(detail_pattern, full_error)

                if detail_match:
                    campo = detail_match.group(1)
                    valor = detail_match.group(2)

                    # Determinar un mensaje amigable según el campo
                    if (
                        "identificacion" in constraint_name.lower()
                        or "identificacion" in campo.lower()
                    ):
                        return f"Ya existe un registro en papelera con la identificación {valor}. El tercero ya fue eliminado anteriormente."
                    elif "email" in constraint_name.lower() or "email" in campo.lower():
                        return f"Ya existe un registro con el email {valor}."
                    else:
                        return f"Ya existe un registro con el valor {valor} en el campo {campo}."
                else:
                    # Si no se puede extraer el detalle, mensaje genérico
                    return "Ya existe un registro con los mismos datos. El tercero podría haber sido eliminado anteriormente."
            # 2. Buscar el patrón de Django para claves foráneas restringidas
            # "Cannot delete some instances of model 'X' because they are referenced through restricted foreign keys: 'Y.field'"
            pattern = r"Cannot delete some instances of model '(\w+)' because they are referenced through restricted foreign keys: '([^']+)'"
            match = re.search(pattern, full_error)
            print(
                f"[DEBUG _extraer_mensaje_error_legible] Pattern match (restricted keys): {match}"
            )

            if match:
                model_name = match.group(1)
                foreign_key = match.group(2)

                # Extraer el nombre del modelo relacionado (ej: DocumentoItem)
                related_model = (
                    foreign_key.split(".")[0] if "." in foreign_key else foreign_key
                )

                # Buscar objetos específicos mencionados en el error
                # El error puede venir en formato: {Modelo(id=X, campo1=valor1, campo2=valor2, ...)}
                # O como tupla: ("mensaje", {Modelo(id=X, ...)})
                # Patrón mejorado para capturar el documento incluso si tiene espacios o caracteres especiales
                obj_pattern = r"\{(\w+)\(id=(\d+)(?:[^)]*documento=([^,)]+))?[^)]*\)\}"
                obj_matches = re.findall(obj_pattern, full_error)
                # Si no encuentra con el patrón anterior, intentar con formato de tupla completa
                if not obj_matches:
                    # Patrón para tupla: ("mensaje", {objeto})
                    # Buscar dentro de la tupla el objeto
                    tuple_pattern = (
                        r",\s*\{(\w+)\(id=(\d+)(?:[^)]*documento=([^,)]+))?[^)]*\)\}"
                    )
                    obj_matches = re.findall(tuple_pattern, full_error)

                objetos_info = []
                for obj_match in obj_matches[:3]:  # Limitar a 3 objetos
                    # obj_match es una tupla de grupos de regex
                    obj_model = obj_match[0]
                    obj_id = obj_match[1]
                    obj_documento = (
                        obj_match[2] if len(obj_match) > 2 and obj_match[2] else None
                    )

                    # Limpiar el documento si tiene comillas o espacios extra
                    if obj_documento:
                        obj_documento = obj_documento.strip().strip("'\"")

                    if obj_documento:
                        objetos_info.append(
                            f"{obj_model} #{obj_id} (Documento: {obj_documento})"
                        )
                    else:
                        objetos_info.append(f"{obj_model} #{obj_id}")

                print(
                    f"[DEBUG _extraer_mensaje_error_legible] Objetos encontrados: {objetos_info}"
                )
                if objetos_info:
                    if len(objetos_info) == 1:
                        resultado = f"No se puede eliminar el tercero porque está siendo utilizado en {related_model}. {objetos_info[0]}"
                        print(
                            f"[DEBUG _extraer_mensaje_error_legible] Retornando (1 objeto): {resultado}"
                        )
                        return resultado
                    else:
                        resultado = f"No se puede eliminar el tercero porque está siendo utilizado en {related_model}. Objetos relacionados: {', '.join(objetos_info)}"
                        print(
                            f"[DEBUG _extraer_mensaje_error_legible] Retornando (múltiples objetos): {resultado}"
                        )
                        return resultado
                else:
                    resultado = f"No se puede eliminar el tercero porque está siendo utilizado en {related_model}"
                    print(
                        f"[DEBUG _extraer_mensaje_error_legible] Retornando (sin objetos): {resultado}"
                    )
                    return resultado

            # 3. Si no coincide con ningún patrón específico, intentar extraer información útil del mensaje
            if (
                "restricted foreign keys" in full_error.lower()
                or "referenced" in full_error.lower()
            ):
                print(
                    f"[DEBUG _extraer_mensaje_error_legible] Buscando modelos en mensaje"
                )
                # Buscar nombres de modelos en el mensaje
                model_pattern = r"model '(\w+)'"
                model_matches = re.findall(model_pattern, full_error)
                print(
                    f"[DEBUG _extraer_mensaje_error_legible] Modelos encontrados: {model_matches}"
                )
                if model_matches:
                    resultado = f"No se puede eliminar el tercero porque está siendo utilizado en {model_matches[0]}"
                    print(
                        f"[DEBUG _extraer_mensaje_error_legible] Retornando (modelo encontrado): {resultado}"
                    )
                    return resultado

            # 4. Si es otro tipo de IntegrityError, intentar extraer información del código de error
            if error_details and error_details.get("error_code"):
                error_code = error_details.get("error_code")
                print(
                    f"[DEBUG _extraer_mensaje_error_legible] Código de error PostgreSQL: {error_code}"
                )

                # Códigos comunes de PostgreSQL
                if error_code == "23505":  # unique_violation
                    return "Ya existe un registro con los mismos datos. Verifique que el tercero no haya sido eliminado anteriormente."
                elif error_code == "23503":  # foreign_key_violation
                    return "No se puede eliminar el tercero porque está siendo utilizado en otras operaciones."
                elif error_code == "23502":  # not_null_violation
                    return "Faltan datos requeridos para completar la operación."

        # Si no es un IntegrityError específico o no se puede extraer más información,
        # devolver el mensaje original limpiado
        print(
            f"[DEBUG _extraer_mensaje_error_legible] No es IntegrityError o no se pudo extraer info, limpiando mensaje"
        )
        mensaje_limpio = full_error if full_error else error_message

        # Remover prefijos innecesarios
        if mensaje_limpio.startswith("Error al eliminar tercero: "):
            mensaje_limpio = mensaje_limpio.replace("Error al eliminar tercero: ", "")
        if mensaje_limpio.startswith("Error de integridad al eliminar tercero: "):
            mensaje_limpio = mensaje_limpio.replace(
                "Error de integridad al eliminar tercero: ", ""
            )

        # Remover información de tipo si está presente
        if " [Tipo:" in mensaje_limpio:
            mensaje_limpio = mensaje_limpio.split(" [Tipo:")[0]

        # Si el mensaje está vacío o es muy genérico, devolver un mensaje más descriptivo
        if not mensaje_limpio or mensaje_limpio.strip() == "Error al eliminar tercero":
            resultado = "No se puede eliminar el tercero. Verifique que no esté siendo utilizado en otras operaciones."
            print(
                f"[DEBUG _extraer_mensaje_error_legible] Mensaje genérico, retornando: {resultado}"
            )
            return resultado

        resultado_final = mensaje_limpio.strip()
        print(
            f"[DEBUG _extraer_mensaje_error_legible] Retornando mensaje final: {resultado_final}"
        )
        return resultado_final

    @staticmethod
    def delete_tercero(user, tercero_id):
        """
        Eliminar un tercero (mover a papelera)
        """
        try:
            from ewoa.common.services.tercero_papelera_services import (
                TerceroPapeleraService,
            )

            TerceroService.validate_permissions(user, "delete")

            try:
                Tercero.objects.get(id=tercero_id)
            except Tercero.DoesNotExist:
                raise TerceroNotFoundError()

            result = TerceroPapeleraService.eliminar_tercero(tercero_id, user)
            print(f"[DEBUG TerceroService] Resultado de eliminar_tercero: {result}")

            if result["success"]:
                return {
                    "message": result["message"],
                    "data": {
                        "papelera_id": result["papelera_id"],
                    },
                }
            else:
                error_message = result.get("message", "Error al eliminar tercero")
                error_type = result.get("error_type", "Unknown")
                error_details = result.get("error_details", {})
                print(
                    f"[DEBUG TerceroService] Error recibido - message: {error_message}"
                )
                print(f"[DEBUG TerceroService] Error recibido - type: {error_type}")
                print(
                    f"[DEBUG TerceroService] Error recibido - details: {error_details}"
                )

                # Si el error indica que está en uso o es ProtectedError/RestrictedError
                if (
                    "uso" in error_message.lower()
                    or "usado" in error_message.lower()
                    or error_type == "ProtectedError"
                    or error_type == "RestrictedError"
                ):
                    # Para RestrictedError, usar el método de extracción para obtener información del mensaje
                    if error_type == "RestrictedError":
                        # El full_error contiene el mensaje con la información de los objetos
                        texto_error = (
                            error_details.get("full_error", "")
                            if error_details
                            else error_message
                        )
                        mensaje_detallado = (
                            TerceroService._extraer_mensaje_error_legible(
                                texto_error, "IntegrityError", error_details
                            )
                        )
                        detail = {
                            "message": MSG_TERCERO_EN_USO,
                            "errors": [
                                {
                                    "code": "TER_005",
                                    "message": mensaje_detallado,
                                    "solution": MSG_SOLUCION_RELACIONES,
                                    "field": "tercero",
                                }
                            ],
                        }
                        raise TerceroInUseError(detail=detail)
                    # Si hay objetos protegidos, incluir información adicional
                    elif error_type == "ProtectedError" and error_details:
                        protected_objects = error_details.get("protected_objects", [])
                        if protected_objects:
                            mensaje = f"El tercero está siendo utilizado en: {', '.join(protected_objects)}"
                            detail = {
                                "message": MSG_TERCERO_EN_USO,
                                "errors": [
                                    {
                                        "code": "TER_005",
                                        "message": mensaje,
                                        "solution": MSG_SOLUCION_RELACIONES,
                                        "field": "tercero",
                                    }
                                ],
                            }
                            raise TerceroInUseError(detail=detail)
                    raise TerceroInUseError()

                # Construir mensaje detallado con información del error
                # Usar el full_error de error_details si está disponible, de lo contrario usar error_message
                texto_error = (
                    error_details.get("full_error", "") if error_details else ""
                )
                if not texto_error:
                    texto_error = error_message

                print(
                    f"[DEBUG TerceroService] Antes de _extraer_mensaje_error_legible:"
                )
                print(f"  - texto_error: {texto_error}")
                print(f"  - error_type: {error_type}")
                print(f"  - error_details: {error_details}")

                mensaje_detallado = TerceroService._extraer_mensaje_error_legible(
                    texto_error, error_type, error_details
                )

                print(
                    f"[DEBUG TerceroService] Mensaje detallado extraído: {mensaje_detallado}"
                )

                raise TerceroDeleteError(
                    mensaje=mensaje_detallado,
                    solucion="Verifique que el tercero no esté siendo utilizado en otras operaciones. Si el problema persiste, contacte al administrador del sistema.",
                )

        except (
            TerceroPermissionError,
            TerceroNotFoundError,
            TerceroInUseError,
            TerceroDeleteError,
        ):
            raise
        except ProtectedError as e:
            # Manejar ProtectedError directamente si no viene del servicio de papelera
            protected_objects = []
            if hasattr(e, "protected_objects"):
                protected_objects = [str(obj) for obj in e.protected_objects[:5]]

            error_message = "No se puede eliminar el tercero porque está siendo utilizado en otras operaciones"
            if protected_objects:
                error_message += (
                    f". Relaciones encontradas: {', '.join(protected_objects)}"
                )

            detail = {
                "message": MSG_TERCERO_EN_USO,
                "errors": [
                    {
                        "code": "TER_005",
                        "message": error_message,
                        "solution": MSG_SOLUCION_RELACIONES,
                        "field": "tercero",
                    }
                ],
            }
            raise TerceroInUseError(detail=detail)
        except IntegrityError as e:
            # Manejar IntegrityError directamente
            error_details = {
                "full_error": str(e),
                "error_code": (
                    getattr(e.__cause__, "pgcode", None)
                    if hasattr(e, "__cause__")
                    else None
                ),
            }
            error_message = TerceroService._extraer_mensaje_error_legible(
                str(e), "IntegrityError", error_details
            )

            raise TerceroDeleteError(
                mensaje=error_message,
                solucion="Verifique que el tercero no esté siendo utilizado en otras operaciones. Si el problema persiste, contacte al administrador del sistema.",
            )
        except Exception as e:
            # Capturar cualquier otro error con información detallada
            error_type = type(e).__name__
            error_details = {"error_message": str(e), "error_class": error_type}
            error_message = TerceroService._extraer_mensaje_error_legible(
                str(e), error_type, error_details
            )

            raise TerceroDeleteError(
                mensaje=error_message,
                solucion="Verifique los datos e intente nuevamente. Si el problema persiste, contacte al administrador del sistema.",
            )

    @staticmethod
    def delete_all(request):
        """
        Eliminar todos los terceros (mover a papelera)
        """
        user = request.user
        TerceroService.validate_permissions(user, "delete")

        tercero_ids = list(Tercero.objects.values_list("id", flat=True))
        if not tercero_ids:
            return {
                "message": "No hay terceros para eliminar",
                "data": {"eliminados": 0, "no_eliminados": 0},
            }

        eliminados = 0
        no_eliminados = 0

        for tercero_id in tercero_ids:
            try:
                TerceroService.delete_tercero(user, tercero_id)
                eliminados += 1
            except (TerceroInUseError, TerceroDeleteError, TerceroNotFoundError):
                no_eliminados += 1

        return {
            "message": "Terceros eliminados exitosamente",
            "data": {
                "eliminados": eliminados,
                "no_eliminados": no_eliminados,
            },
        }

    @staticmethod
    def get_tercero_by_id(user, tercero_id):
        """
        Obtener un tercero por ID con validación de permisos.
        """
        try:
            TerceroService.validate_permissions(user, "read")

            try:
                tercero = Tercero.objects.get(id=tercero_id)
            except Tercero.DoesNotExist:
                raise TerceroNotFoundError()

            serializer = TerceroDetailSerializer(tercero)
            response_data = serializer.data

            return {"message": "Información del tercero", "data": response_data}

        except (TerceroPermissionError, TerceroNotFoundError):
            raise
        except Exception:
            raise TerceroNotFoundError()

    @staticmethod
    def get_terceros_list(user, filters=None):
        """
        Obtener lista de terceros con filtros.
        """
        try:
            TerceroService.validate_permissions(user, "read")

            queryset = Tercero.objects.all()

            # Aplicar filtros si existen
            if filters:
                # Implementar filtros según la documentación
                pass

            serializer = TerceroSerializer(queryset, many=True)
            return {"message": "Lista de Terceros", "data": serializer.data}

        except TerceroPermissionError:
            raise
        except Exception as e:
            raise TerceroValidationError(
                campo="filtros", mensaje=f"Error al obtener lista de terceros: {str(e)}"
            )
