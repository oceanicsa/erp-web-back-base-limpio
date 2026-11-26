import re
from typing import Any, Dict, Optional, Tuple

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from psycopg2 import errors as pg_errors
from rest_framework.exceptions import ValidationError as DRFValidationError


def validar_identificacion(value):
    value = value.upper()
    if not re.fullmatch(r"[A-Z0-9]+", value):
        raise ValidationError(
            "Solo puede contener letras (A-Z) y números (0-9), sin espacios ni caracteres especiales."
        )


def obtener_case_descripcion() -> int:
    """
    Obtiene la configuración de case para campos de descripción desde la configuración general.

    Returns:
        int: 0 para entrada libre, 1 para mayúscula. Default: 0
    """
    try:
        # Import local para evitar circular import durante el arranque de modelos.
        from ewoa.core.models.configuracion_general import ConfiguracionGeneral

        config = ConfiguracionGeneral.objects.filter(
            configuracion="case_descripcion"
        ).first()

        if config and config.valor_numero is not None:
            # Validar que sea 0 o 1
            case = int(config.valor_numero)
            return case if case in [0, 1] else 0

        return 0  # Default: entrada libre
    except (ImportError, AttributeError, ValueError, TypeError):
        # Si hay algún error al obtener la configuración, usar default
        return 0


def normalizar_descripcion(
    value: Optional[str], case: Optional[int] = None
) -> Optional[str]:
    """
    Normaliza el texto de descripción según el case configurado.

    Si case no se proporciona, obtiene automáticamente la configuración desde
    la configuración general de la empresa.

    Args:
        value: Valor de la descripción a normalizar
        case: Configuración de case (0: entrada libre, 1: mayúscula).
              Si es None, obtiene la configuración automáticamente. Default: None

    Returns:
        Texto normalizado según el case, o None si value es None o vacío
    """
    if not value or (isinstance(value, str) and not value.strip()):
        return value

    # Convertir a string si no lo es
    value = str(value)

    # Obtener case si no se proporciona
    if case is None:
        case = obtener_case_descripcion()

    # Aplicar case según configuración
    if case == 1:  # Mayúscula
        return value.upper()
    else:  # case == 0: Entrada libre
        return value


def normalizar_codigo(value: Optional[str]) -> Optional[str]:
    """
    Normaliza el valor del código aplicando las reglas de formato:
    - Elimina espacios al inicio y al final
    - Convierte a mayúsculas

    Args:
        value: Valor del código a normalizar

    Returns:
        Código normalizado o None/valor original si está vacío
    """
    if value is None:
        return value

    value = str(value).strip()
    if not value:
        return value

    return value.upper()


def validar_telefono(value: Optional[str]) -> None:
    """
    Validador para números de teléfono o celulares (mobiles).

    Reglas:
    - Solo dígitos, opcionalmente permitir +, () y - (depende del formato local)
    - Sin espacios internos (a menos que se formatee)
    - Formato E.164 para compatibilidad internacional (ej. +573001234567)
    - Formatos locales permitidos: (300)1234567, 300-123-4567, (300)123-4567, etc.

    Args:
        value: Valor del teléfono a validar

    Raises:
        ValidationError: Si el formato del teléfono no es válido
    """
    # Permitir valores vacíos (None o string vacío) ya que el campo es opcional
    if not value or (isinstance(value, str) and not value.strip()):
        return

    # Convertir a string si no lo es
    value = str(value).strip()

    # Remover espacios
    if " " in value:
        raise ValidationError(
            "El teléfono no puede contener espacios. Use formato E.164 (ej. +573001234567) "
            "o formato local sin espacios (ej. (300)1234567 o 300-123-4567)."
        )

    # Validar que solo contenga caracteres permitidos: dígitos, +, (, ), -
    # El + solo puede estar al inicio
    if not re.match(r"^\+?[0-9()\-]+$", value):
        raise ValidationError(
            "El teléfono solo puede contener dígitos, y opcionalmente los caracteres: "
            "+ (solo al inicio), paréntesis () y guiones (-). "
            "Ejemplos válidos: +573001234567, (300)1234567, 300-123-4567."
        )

    # Validar que el + solo esté al inicio si está presente
    if value.count("+") > 1 or ("+" in value and not value.startswith("+")):
        raise ValidationError(
            "El símbolo + solo puede aparecer al inicio del número (formato E.164)."
        )

    # Extraer solo los dígitos para validar longitud
    digits_only = re.sub(r"[^\d]", "", value)

    # Validar longitud: mínimo 7 dígitos (números locales cortos) y máximo 15 (estándar E.164)
    if len(digits_only) < 7:
        raise ValidationError("El teléfono debe contener al menos 7 dígitos.")

    if len(digits_only) > 15:
        raise ValidationError(
            "El teléfono no puede contener más de 15 dígitos (estándar E.164)."
        )

    # Validar formato de paréntesis (deben estar balanceados y contener dígitos)
    if "(" in value or ")" in value:
        if value.count("(") != value.count(")"):
            raise ValidationError("Los paréntesis deben estar balanceados.")
        # Validar que los paréntesis contengan dígitos
        if not re.search(r"\(\d+\)", value):
            raise ValidationError(
                "Los paréntesis deben contener dígitos. Ejemplo válido: (300)1234567."
            )

    # Si tiene +, debe ser formato E.164 estricto (solo dígitos después del +)
    if value.startswith("+") and not re.match(r"^\+\d+$", value):
        raise ValidationError(
            "El formato E.164 (con +) solo permite dígitos después del símbolo +. "
            "Ejemplo válido: +573001234567."
        )


def validar_descripcion(value: Optional[str]) -> None:
    """
    Validador para campos de descripción.

    Reglas:
    - Permite datos alfanuméricos, tildes, eñes, símbolos, caracteres especiales
    - No restringe caracteres (permite cualquier carácter Unicode)
    - Valida que sea un string válido

    Args:
        value: Valor de la descripción a validar

    Raises:
        ValidationError: Si el valor no es un string válido
    """
    # Permitir valores vacíos (None o string vacío) ya que el campo puede ser opcional
    if not value or (isinstance(value, str) and not value.strip()):
        return

    # Validar que sea un string
    if not isinstance(value, str):
        raise ValidationError("La descripción debe ser un texto válido.")

    # No hay restricciones de caracteres - permite cualquier carácter Unicode
    # Esto incluye alfanuméricos, tildes, eñes, símbolos, caracteres especiales
    # El validador solo verifica que sea un string válido


CODIGO_REGEX = re.compile(r"^[A-Z0-9-]+$")


def validar_codigo(value: Optional[str]) -> None:
    """
    Validador para campos de código.

    Reglas:
    - Solo permite caracteres alfanuméricos (A-Z, 0-9) y el guion (-)
    - Debe estar en mayúsculas
    - No permite espacios
    - No permite tildes, eñes ni otros símbolos especiales

    Args:
        value: Valor del código a validar

    Raises:
        ValidationError: Si el código incumple alguna de las reglas
    """
    if value is None:
        return

    if not isinstance(value, str):
        value = str(value)

    value = value.strip()
    if not value:
        return

    if re.search(r"\s", value):
        raise ValidationError("El código no puede contener espacios.")

    if value != value.upper():
        raise ValidationError("El código debe estar en mayúsculas.")

    if not CODIGO_REGEX.fullmatch(value):
        raise ValidationError(
            "El código solo puede contener caracteres alfanuméricos (A-Z, 0-9) "
            "y guiones (-), sin tildes ni símbolos especiales."
        )


def handle_errors(errors):
    if isinstance(errors, DRFValidationError):
        return errors.detail
    elif isinstance(errors, dict):
        return errors
    elif isinstance(errors, ValidationError):
        error_list = [str(error) for error in errors.messages]
        return error_list
    elif (
        isinstance(errors, IntegrityError)
        and hasattr(errors, "__cause__")
        and hasattr(errors.__cause__, "pgcode")
    ):
        pgcode = errors.__cause__.pgcode
        if pgcode == pg_errors.UNIQUE_VIOLATION:
            return "Ya existe un registro con los mismos datos"
        elif pgcode == pg_errors.NOT_NULL_VIOLATION:
            return "Faltan campos requeridos (NOT NULL)"
        elif pgcode == pg_errors.FOREIGN_KEY_VIOLATION:
            return "No se puede realizar la operación porque hay registros relacionados (clave foránea)"
        else:
            return f"Error de base de datos (código {pgcode})"
    else:
        error_str = str(errors)
        return f"Ha ocurrido un error al procesar la solicitud: {error_str}"


def replace_slug_placeholder(message: str, field_name: Optional[str]) -> str:
    """Reemplaza la palabra 'slug' en el mensaje por el nombre real del campo."""
    if not field_name or not isinstance(message, str):
        return message

    replacements = [
        '"slug"',
        "'slug'",
        "slug",
    ]
    for pattern in replacements:
        if pattern in message:
            message = message.replace(pattern, field_name)
    return message


def extract_error_message_from_string(error_string: str) -> Tuple[Optional[str], str]:
    """
    Extrae el campo y el mensaje útil de un string que contiene ErrorDetail.

    Ejemplo:
    Input: "{'descripcion': [ErrorDetail(string='Asegúrese de que este campo no tenga más de 250 caracteres.', code='max_length')]}"
    Output: ("descripcion", "Asegúrese de que este campo no tenga más de 250 caracteres.")

    Args:
        error_string: String que puede contener representaciones de ErrorDetail

    Returns:
        Tupla (campo, mensaje) o (None, mensaje_original) si no se encuentra patrón
    """
    if not isinstance(error_string, str):
        return (None, str(error_string))

    # Buscar el campo: patrón {'campo': ...} o {"campo": ...}
    field_pattern = r"['\"]([^'\"]+)['\"]\s*:\s*\["
    field_match = re.search(field_pattern, error_string)
    field_name = field_match.group(1) if field_match else None

    # Buscar patrones como: string='mensaje' o string="mensaje"
    # Patrón 1: string='...' (con comillas simples) - maneja también comillas escapadas
    pattern1 = r"string='((?:[^'\\]|\\.)*)'"
    match1 = re.search(pattern1, error_string)
    if match1:
        # Desescapar caracteres especiales si los hay
        message = match1.group(1).replace("\\'", "'").replace("\\\\", "\\")
        return (field_name, message)

    # Patrón 2: string="..." (con comillas dobles) - maneja también comillas escapadas
    pattern2 = r'string="((?:[^"\\]|\\.)*)"'
    match2 = re.search(pattern2, error_string)
    if match2:
        # Desescapar caracteres especiales si los hay
        message = match2.group(1).replace('\\"', '"').replace("\\\\", "\\")
        return (field_name, message)

    # Si no encuentra el patrón, devolver el string original
    return (field_name, error_string)


def clean_error_response(response_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Limpia los mensajes de error en una respuesta, extrayendo el texto útil
    de los ErrorDetail cuando están representados como strings.

    Procesa recursivamente la estructura de errores para encontrar y limpiar
    todos los mensajes que contengan representaciones de ErrorDetail.
    También extrae el campo del error y lo actualiza en la estructura.

    Args:
        response_data: Diccionario con la estructura de respuesta de error

    Returns:
        Diccionario con los mensajes de error limpios
    """
    if not isinstance(response_data, dict):
        return response_data

    cleaned_response = response_data.copy()

    # Función auxiliar para procesar un item de error
    def process_error_item(error_item):
        """Procesa un item de error individual"""
        if isinstance(error_item, dict):
            cleaned_item = error_item.copy()
            # Limpiar el campo 'message' si existe
            if "message" in cleaned_item:
                message_value = cleaned_item["message"]

                # Si el mensaje es un diccionario (múltiples campos)
                if isinstance(message_value, dict):
                    # Crear un objeto de error separado para cada campo
                    processed_errors = []
                    for field_name, field_errors in message_value.items():
                        # field_errors puede ser una lista o un string
                        if isinstance(field_errors, list):
                            # Procesar cada mensaje de la lista
                            for error_msg in field_errors:
                                new_error = {
                                    "code": cleaned_item.get("code", ""),
                                    "message": replace_slug_placeholder(
                                        str(error_msg), field_name
                                    ),
                                    "field": field_name,
                                }
                                # Agregar solution si existe
                                if "solution" in cleaned_item:
                                    new_error["solution"] = cleaned_item["solution"]
                                processed_errors.append(new_error)
                        elif isinstance(field_errors, str):
                            # Si es un string directo
                            new_error = {
                                "code": cleaned_item.get("code", ""),
                                "message": replace_slug_placeholder(
                                    field_errors, field_name
                                ),
                                "field": field_name,
                            }
                            # Agregar solution si existe
                            if "solution" in cleaned_item:
                                new_error["solution"] = cleaned_item["solution"]
                            processed_errors.append(new_error)
                    return processed_errors
                # Si el mensaje es un string (caso original)
                elif isinstance(message_value, str):
                    extracted_field, cleaned_message = (
                        extract_error_message_from_string(message_value)
                    )
                    # Actualizar el mensaje limpio
                    cleaned_item["message"] = replace_slug_placeholder(
                        cleaned_message, extracted_field or cleaned_item.get("field")
                    )
                    # Si se extrajo un campo, actualizar el campo del error
                    if extracted_field:
                        cleaned_item["field"] = extracted_field
                    return [cleaned_item]
                else:
                    # Si no es dict ni string, mantenerlo tal cual
                    return [cleaned_item]
            else:
                # Si no hay message, mantener el item tal cual
                return [cleaned_item]
        elif isinstance(error_item, str):
            extracted_field, cleaned_message = extract_error_message_from_string(
                error_item
            )
            if extracted_field:
                return [
                    {
                        "message": replace_slug_placeholder(
                            cleaned_message, extracted_field
                        ),
                        "field": extracted_field,
                    }
                ]
            else:
                return [cleaned_message]
        else:
            return [error_item]

    # Procesar el campo 'errors' si existe
    if "errors" in cleaned_response:
        errors_value = cleaned_response["errors"]

        # Caso 1: errors es una lista directamente
        if isinstance(errors_value, list):
            cleaned_errors_list = []
            for error_item in errors_value:
                processed = process_error_item(error_item)
                cleaned_errors_list.extend(processed)
            cleaned_response["errors"] = cleaned_errors_list

        # Caso 2: errors es un diccionario con campos como keys
        elif isinstance(errors_value, dict):
            cleaned_errors = {}
            for field, error_list in errors_value.items():
                if isinstance(error_list, list):
                    cleaned_error_list = []
                    for error_item in error_list:
                        processed = process_error_item(error_item)
                        cleaned_error_list.extend(processed)
                    cleaned_errors[field] = cleaned_error_list
                else:
                    cleaned_errors[field] = error_list
            cleaned_response["errors"] = cleaned_errors

    return cleaned_response
