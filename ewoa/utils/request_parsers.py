"""
Utilidades para parsear parámetros de request.

Este módulo centraliza funciones para extraer y convertir parámetros
de query strings en los tipos de datos apropiados.
"""

from typing import List, Optional, Union


def parse_int_param(
    query_params, param_name: str, default: Optional[int] = None
) -> Optional[int]:
    """
    Extrae un parámetro del query string y lo convierte a entero.

    Args:
        query_params: QueryDict del request (request.query_params o request.GET)
        param_name: Nombre del parámetro a extraer
        default: Valor por defecto si el parámetro no existe o es vacío

    Returns:
        El valor convertido a int o el valor por defecto

    Example:
        periodo_anio = parse_int_param(request.query_params, "periodo_anio")
        limite = parse_int_param(request.query_params, "limite", default=10)
    """
    value = query_params.get(param_name)
    if value:
        try:
            return int(value)
        except (ValueError, TypeError):
            return default
    return default


def parse_int_list_param(
    query_params, param_name: str, separator: str = ","
) -> List[int]:
    """
    Extrae un parámetro del query string con valores separados y los convierte a lista de enteros.

    Args:
        query_params: QueryDict del request (request.query_params o request.GET)
        param_name: Nombre del parámetro a extraer
        separator: Separador de valores (default: ",")

    Returns:
        Lista de enteros (vacía si el parámetro no existe)

    Example:
        bodega_ids = parse_int_list_param(request.query_params, "bodega_ids")
        # "1,2,3" -> [1, 2, 3]
    """
    value = query_params.get(param_name, "")
    if not value:
        return []

    result = []
    for item in value.split(separator):
        item = item.strip()
        if item:
            try:
                result.append(int(item))
            except (ValueError, TypeError):
                continue
    return result


def parse_bodegas_ids_param(query_params) -> List[int]:
    """
    IDs de bodega desde query: ``bodega_ids`` (export PDF) o ``bodegas`` (IA).
    """
    ids = parse_int_list_param(query_params, "bodega_ids")
    if ids:
        return ids
    return parse_int_list_param(query_params, "bodegas")


def parse_str_list_param(
    query_params, param_name: str, separator: str = ","
) -> List[str]:
    """
    Extrae un parámetro del query string con valores separados y los devuelve como lista de strings.

    Args:
        query_params: QueryDict del request (request.query_params o request.GET)
        param_name: Nombre del parámetro a extraer
        separator: Separador de valores (default: ",")

    Returns:
        Lista de strings (vacía si el parámetro no existe)

    Example:
        prefijos = parse_str_list_param(request.query_params, "prefijos")
        # "FE,POS,NC" -> ["FE", "POS", "NC"]
    """
    value = query_params.get(param_name, "")
    if not value:
        return []

    result = []
    for item in value.split(separator):
        item = item.strip()
        if item:
            result.append(item)
    return result


def parse_str_param(
    query_params, param_name: str, default: Optional[str] = None
) -> Optional[str]:
    """
    Extrae un parámetro del query string como string limpio.

    Args:
        query_params: QueryDict del request (request.query_params o request.GET)
        param_name: Nombre del parámetro a extraer
        default: Valor por defecto si el parámetro no existe o es vacío

    Returns:
        El valor como string (strip aplicado) o el valor por defecto

    Example:
        referencia = parse_str_param(request.query_params, "referencia")
    """
    value = query_params.get(param_name, "")
    if value:
        value = value.strip()
        return value if value else default
    return default


def parse_bool_param(
    value: Union[str, dict, None],
    param_name: Optional[str] = None,
    default: Optional[bool] = None,
) -> Optional[bool]:
    """
    Extrae un parámetro y lo convierte a booleano.

    Soporta dos formas de uso:
    1. parse_bool_param(request.query_params, "param_name") - extrae del QueryDict
    2. parse_bool_param("true") - convierte directamente el string

    Args:
        value: QueryDict del request O string a convertir
        param_name: Nombre del parámetro a extraer (solo si value es QueryDict)
        default: Valor por defecto si el parámetro no existe o no se puede parsear

    Returns:
        True si el valor es "true", "1", "yes", "si", "sí" (case insensitive)
        False si el valor es "false", "0", "no"
        None si el valor no es reconocido y default es None

    Example:
        # Forma 1: Desde QueryDict
        incluir_inactivos = parse_bool_param(request.query_params, "incluir_inactivos")

        # Forma 2: Directamente desde string
        activo = parse_bool_param("true")  # True
        activo = parse_bool_param("false")  # False
        activo = parse_bool_param("invalid")  # None
    """
    # Determinar el valor a parsear
    str_value = None

    if isinstance(value, str):
        # Forma 2: valor directo
        str_value = value.strip() if value else None
    elif hasattr(value, "get") and param_name:
        # Forma 1: QueryDict
        str_value = value.get(param_name, "")
        str_value = str_value.strip() if str_value else None

    if not str_value:
        return default

    # Convertir a minúsculas para comparación
    str_value_lower = str_value.lower()

    # Valores que se consideran True
    if str_value_lower in ("true", "1", "yes", "si", "sí"):
        return True

    # Valores que se consideran False
    if str_value_lower in ("false", "0", "no"):
        return False

    # Valor no reconocido
    return default
