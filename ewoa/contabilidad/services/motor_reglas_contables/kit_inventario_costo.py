"""Costo/inventario en FV con kits: explosión CONK en lugar de la línea kit."""

from __future__ import annotations

from ewoa.inventory.models.documentos import Documento, DocumentoItem, OrigenChoices


def linea_kit_con_documento_consumo(documento: Documento, item: DocumentoItem) -> bool:
    """True si la línea es kit y la FV ya tiene documento de consumo (CONK)."""
    producto = item.producto
    if producto is None or not producto.es_kit:
        return False
    return documento.documento_consumo_kit_id is not None


def items_explosion_kit_para_inventario_costo(
    documento: Documento,
) -> list[DocumentoItem]:
    """Ítems de explosión del CONK vinculado a la FV."""
    conk_id = documento.documento_consumo_kit_id
    if not conk_id:
        return []
    return list(
        DocumentoItem.objects.filter(
            documento_id=conk_id,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
        ).select_related(
            "producto__tipo_inventario",
            "impuesto_iva",
            "impuesto_inc",
            "tercero",
            "bodega",
        )
    )
