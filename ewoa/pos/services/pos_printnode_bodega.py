"""
Resolución de impresora PrintNode por bodega (monedero / tirilla POS).
"""

from __future__ import annotations

from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import Documento
from ewoa.pos.models.bodega_secciones import PosBodegaConfiguracion
from ewoa.pos.models.kds import PosKdsSeccion


def _bodega_id_desde_mesa(documento: Documento) -> int | None:
    mesa = getattr(documento, "mesa", None)
    if mesa is None:
        return None
    seccion_bodega = getattr(mesa, "seccion_bodega", None)
    bodega = getattr(seccion_bodega, "bodega", None) if seccion_bodega else None
    bodega_id = getattr(bodega, "id", None)
    return int(bodega_id) if bodega_id else None


def _bodega_id_desde_items_o_prefijo(documento: Documento) -> int | None:
    """FV / diseño B sin mesa: bodega del ítem o prefijo activo."""
    item = (
        documento.documentos_items.order_by("numero_item", "id")
        .select_related("bodega")
        .first()
    )
    if item and item.bodega_id:
        return int(item.bodega_id)
    prefijo = (documento.prefijo or "").strip()
    if prefijo:
        bodega = Bodega.objects.filter(prefijo=prefijo, activo=True).first()
        if bodega:
            return int(bodega.id)
    return None


def resolver_bodega_id_desde_documento(documento: Documento) -> int | None:
    bodega_id = _bodega_id_desde_mesa(documento)
    if bodega_id is not None:
        return bodega_id
    return _bodega_id_desde_items_o_prefijo(documento)


def resolver_impresora_bodega(bodega_id: int | None) -> tuple[int, str] | None:
    """Impresora de bodega (monedero) o primera sección KDS con impresora."""
    if bodega_id is None:
        return None

    config = PosBodegaConfiguracion.objects.filter(bodega_id=bodega_id).first()
    if config and config.impresora_id:
        return int(config.impresora_id), (config.nombre_impresora or "").strip()

    seccion = (
        PosKdsSeccion.objects.filter(bodega_id=bodega_id)
        .exclude(impresora_id__isnull=True)
        .exclude(impresora_id=0)
        .order_by("descripcion")
        .first()
    )
    if seccion and seccion.impresora_id:
        return int(seccion.impresora_id), (seccion.nombre_impresora or "").strip()

    return None
