"""Utilidades para aplicar defaults del modelo al importar desde Excel."""

from typing import Any, Dict, Optional, Type

from django.core.exceptions import FieldDoesNotExist
from django.db import models


def normalizar_campos_para_create(
    model_class: Type[models.Model], campos: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Celdas vacías en Excel → None. Si el campo del modelo tiene default (o es booleano),
    aplicar ese valor en lugar de enviar None a create().
    """
    normalized: Dict[str, Any] = {}
    for key, value in campos.items():
        is_empty = value is None or (
            isinstance(value, str) and str(value).strip() == ""
        )
        if not is_empty:
            normalized[key] = value
            continue
        try:
            field = model_class._meta.get_field(key)
        except FieldDoesNotExist:
            continue
        # Preferir default del modelo (p. ej. choices con default=0) antes de NULL.
        if getattr(field, "null", False) and not field.has_default():
            normalized[key] = None
        elif field.has_default():
            normalized[key] = field.get_default()
        elif getattr(field, "choices", None):
            normalized[key] = None
        elif isinstance(field, (models.BooleanField, models.NullBooleanField)):
            normalized[key] = False
        elif getattr(field, "blank", False):
            normalized[key] = None
    return normalized


def campo_importacion_permite_vacio(
    model_class: Type[models.Model], field_name: str
) -> bool:
    """True si una celda vacía puede resolverse sin error (default, null o blank)."""
    try:
        field = model_class._meta.get_field(field_name)
    except FieldDoesNotExist:
        return False
    if field.has_default():
        return True
    if getattr(field, "blank", False) or getattr(field, "null", False):
        return True
    if isinstance(field, (models.BooleanField, models.NullBooleanField)):
        return True
    return False


def campo_importacion_permite_vacio_en_contexto(
    model_class: Type[models.Model],
    field_name: str,
    campos: Optional[Dict[str, Any]] = None,
) -> bool:
    """Como campo_importacion_permite_vacio, con reglas de negocio de la fila importada."""
    # Catálogo ``codigo``: nunca obligatorio en Excel (se auto-genera).
    if field_name == "codigo":
        return True
    if field_name == "precio" and model_class.__name__ == "Producto":
        return True
    if campos:
        if field_name == "tipo_impuesto_licor" and not campos.get("con_impuesto_licor"):
            return True
        if field_name == "tipo_impuesto_licor_descripcion":
            return True
    if field_name.endswith("_descripcion"):
        try:
            model_class._meta.get_field(field_name)
        except FieldDoesNotExist:
            return True
    try:
        model_class._meta.get_field(field_name)
    except FieldDoesNotExist:
        # Campo del modelo de importación que no existe en destino: no validar como obligatorio.
        return True
    return campo_importacion_permite_vacio(model_class, field_name)
