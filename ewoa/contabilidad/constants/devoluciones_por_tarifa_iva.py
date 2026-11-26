"""
Alcance WI 1403 — devoluciones NC por tarifa IVA (19, 5, exento, excluido).

Solo: materia prima + factura compra, mercancía + FV, servicio + FV.
"""

from __future__ import annotations

import unicodedata

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_inventario import (
    TipoDeInventario,
    TipoInventarioClasificacionChoices,
)

FV = TipoDocumentoConstants.CLASE_FACTURA_VENTA
FC = TipoDocumentoConstants.CLASE_FACTURA_COMPRA


def _normalizar_descripcion_tipo(descripcion: str) -> str:
    texto = (descripcion or "").strip().lower()
    texto = unicodedata.normalize("NFD", texto)
    return "".join(c for c in texto if unicodedata.category(c) != "Mn")


def aplica_devoluciones_nc_por_tarifa_iva(
    tipo_inventario: TipoDeInventario,
    clase_documento: int,
) -> bool:
    """True si la parametrización y el motor usan cuenta devolución por tarifa IVA."""
    clase = int(clase_documento)
    clasif = int(getattr(tipo_inventario, "tipo_inventario", 0) or 0)

    if clasif == TipoInventarioClasificacionChoices.MATERIA_PRIMA and clase == FC:
        return True
    if clasif == TipoInventarioClasificacionChoices.MERCANCIA and clase == FV:
        return True
    if clasif == TipoInventarioClasificacionChoices.SERVICIO and clase == FV:
        return True

    desc = _normalizar_descripcion_tipo(
        str(getattr(tipo_inventario, "descripcion", "") or "")
    )
    if desc == "materia prima" and clase == FC:
        return True
    if desc == "mercancia" and clase == FV:
        return True
    if desc == "servicio" and clase == FV:
        return True
    return False
