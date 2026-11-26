"""Resolución dinámica de modelos Django para etiquetas de bitácora."""

from __future__ import annotations

from typing import Dict, Optional, Type

from django.apps import apps
from django.db import models

_model_by_class: Dict[str, Optional[Type[models.Model]]] = {}


def model_class_from_log(tabla: str, content_type=None) -> Optional[Type[models.Model]]:
    if content_type is not None:
        model = content_type.model_class()
        if model is not None:
            return model

    nombre = (tabla or "").strip()
    if not nombre:
        return None
    if nombre in _model_by_class:
        return _model_by_class[nombre]

    encontrado: Optional[Type[models.Model]] = None
    for model in apps.get_models():
        if model.__name__ == nombre:
            encontrado = model
            break
    _model_by_class[nombre] = encontrado
    return encontrado


def etiqueta_singular_modelo(
    tabla: str, content_type=None, *, fallback: str = "registro"
) -> str:
    model = model_class_from_log(tabla, content_type)
    if model is not None:
        return str(model._meta.verbose_name)
    if tabla:
        return tabla.replace("_", " ")
    return fallback


def etiqueta_plural_modelo(tabla: str, content_type=None) -> str:
    model = model_class_from_log(tabla, content_type)
    if model is not None:
        return str(model._meta.verbose_name_plural)
    if tabla:
        return tabla.replace("_", " ")
    return "registros"


def verbose_name_campo(model: Optional[Type[models.Model]], campo: str) -> str:
    clave = (campo or "").strip()
    if not clave or model is None:
        return clave.replace("_", " ")
    try:
        return str(model._meta.get_field(clave).verbose_name)
    except Exception:
        return clave.replace("_", " ")


def campo_es_relacion_inversa(model: Optional[Type[models.Model]], campo: str) -> bool:
    clave = (campo or "").strip()
    if not clave or model is None:
        return False
    try:
        field = model._meta.get_field(clave)
    except Exception:
        return clave.endswith("_set")
    return bool(getattr(field, "auto_created", False)) and not getattr(
        field, "concrete", True
    )
