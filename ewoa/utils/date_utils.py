from datetime import date, datetime
from typing import Tuple, Union


def parse_date_string(date_string: str, date_format: str = "%Y-%m-%d") -> date:
    try:
        return datetime.strptime(date_string, date_format).date()
    except ValueError as e:
        raise ValueError(
            f"Formato de fecha inválido '{date_string}'. Use {date_format}"
        ) from e


def safe_parse_date(
    date_value: Union[str, date], date_format: str = "%Y-%m-%d"
) -> date:
    if isinstance(date_value, date):
        return date_value
    return parse_date_string(date_value, date_format)


def validar_rango_fechas(
    fecha_desde: str, fecha_hasta: str, date_format: str = "%Y-%m-%d"
) -> Tuple[date, date]:
    """
    Valida y convierte un rango de fechas de string a objetos date.

    Args:
        fecha_desde: Fecha inicial en formato string.
        fecha_hasta: Fecha final en formato string.
        date_format: Formato de las fechas (por defecto YYYY-MM-DD).

    Returns:
        Tupla (fecha_desde_obj, fecha_hasta_obj) con objetos date.

    Raises:
        ValueError: Si el formato es inválido o fecha_hasta < fecha_desde.
    """
    try:
        fecha_desde_obj = datetime.strptime(fecha_desde, date_format).date()
        fecha_hasta_obj = datetime.strptime(fecha_hasta, date_format).date()
    except (ValueError, TypeError) as e:
        raise ValueError(f"Formato de fecha inválido: {e}")

    if fecha_hasta_obj < fecha_desde_obj:
        raise ValueError("La fecha final debe ser mayor o igual a la fecha inicial")

    return fecha_desde_obj, fecha_hasta_obj
