"""Coerción de valores típicos en payloads POS (query/body sin serializer)."""


def coerce_bool_param(value) -> bool:
    """
    Interpreta booleanos enviados como string (p. ej. query params o JSON plano)
    sin usar bool("false") == True.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if value is None:
        return False
    s = str(value).strip().lower()
    if s in ("0", "false", "no", "f", "n", "off", ""):
        return False
    if s in ("1", "true", "si", "sí", "yes", "y", "on"):
        return True
    return False


def is_blank(value) -> bool:
    """Retorna True para None o strings vacíos/espacios."""
    return value is None or (isinstance(value, str) and not value.strip())
