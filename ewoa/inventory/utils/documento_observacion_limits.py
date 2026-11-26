"""Límites de observaciones en cabecera e ítems de documento."""

from typing import Any, Dict

from ewoa.inventory.constants.documento_constants import (
    LIMITE_OBSERVACIONES_DOCUMENTO_CABECERA,
    LIMITE_OBSERVACIONES_DOCUMENTO_ITEM,
)
from ewoa.inventory.errors.errores_documento import (
    DocumentoCreateError,
    DocumentoUpdateError,
)
from ewoa.inventory.errors.errores_documento_item import DocumentoItemCreateError


def validar_longitud_observaciones_cabecera_documento(
    data: Dict[str, Any], *, es_creacion: bool = False
) -> None:
    if "observaciones" not in data:
        return
    obs = data.get("observaciones")
    if obs is None:
        return
    texto = str(obs).strip()
    if len(texto) <= LIMITE_OBSERVACIONES_DOCUMENTO_CABECERA:
        return
    mensaje = (
        f"La observación del documento no puede superar "
        f"{LIMITE_OBSERVACIONES_DOCUMENTO_CABECERA} caracteres."
    )
    solucion = "Acorte el texto de observaciones en la cabecera."
    if es_creacion:
        raise DocumentoCreateError(mensaje=mensaje, solucion=solucion)
    raise DocumentoUpdateError(mensaje=mensaje, solucion=solucion)


def validar_longitud_observaciones_item_documento(data: Dict[str, Any]) -> None:
    if "observaciones" not in data:
        return
    obs = data.get("observaciones")
    if obs is None:
        return
    texto = str(obs).strip()
    if len(texto) <= LIMITE_OBSERVACIONES_DOCUMENTO_ITEM:
        return
    raise DocumentoItemCreateError(
        mensaje=(
            f"La observación del ítem no puede superar "
            f"{LIMITE_OBSERVACIONES_DOCUMENTO_ITEM} caracteres."
        ),
        solucion="Acorte la observación en el detalle del producto.",
    )
