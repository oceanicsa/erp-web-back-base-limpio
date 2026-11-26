"""Clases de documento permitidas por clasificación de tipo de inventario."""

from __future__ import annotations

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_inventario import TipoInventarioClasificacionChoices

_CLASES_TODAS = frozenset(TipoDocumentoConstants.get_clase_naturaleza_rules().keys())

# Compras / entradas al inventario (materia prima e insumos se adquieren, no se venden como FV).
_CLASES_COMPRA_ENTRADA = frozenset(
    {
        TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_DOC_SOPORTE,
        TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE,
    }
)

_CLASES_POR_CLASIFICACION: dict[int, frozenset[int]] = {
    TipoInventarioClasificacionChoices.MATERIA_PRIMA: _CLASES_COMPRA_ENTRADA,
    TipoInventarioClasificacionChoices.NO_DEFINIDO: _CLASES_TODAS,
    TipoInventarioClasificacionChoices.MERCANCIA: _CLASES_TODAS,
    TipoInventarioClasificacionChoices.SERVICIO: _CLASES_TODAS,
    TipoInventarioClasificacionChoices.ACTIVO_FIJO: _CLASES_COMPRA_ENTRADA,
}


def clases_documento_para_tipo_inventario(
    tipo_inventario,
    *,
    clasificacion: int | None = None,
) -> frozenset[int]:
    """
    Devuelve las clases de documento que aplican a la parametrización contable.

    Materia prima y activo fijo solo admiten documentos de compra/entrada; el resto
    admite venta y compra.
    """
    if clasificacion is None and tipo_inventario is not None:
        clasificacion = int(getattr(tipo_inventario, "tipo_inventario", 0) or 0)
    if clasificacion is None:
        return _CLASES_TODAS
    return _CLASES_POR_CLASIFICACION.get(clasificacion, _CLASES_TODAS)
