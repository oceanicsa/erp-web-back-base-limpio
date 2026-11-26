"""
Registro de líneas eliminadas tras comanda KDS y notificación WebSocket.
"""

from __future__ import annotations

from ewoa.inventory.models.documentos import Documento, DocumentoItem
from ewoa.pos.models.kds import PosKdsItemEliminado, PosKdsItemInfo


def registrar_item_eliminado_kds_si_comandado(
    user,
    item: DocumentoItem,
    *,
    observaciones: str,
) -> PosKdsItemEliminado | None:
    """
    Si la línea tenía ``PosKdsItemInfo``, persiste el snapshot y notifica al KDS.
    Debe llamarse **antes** de borrar el ``DocumentoItem``.
    """
    if not PosKdsItemInfo.objects.filter(documento_item_id=item.pk).exists():
        return None

    prod = item.producto
    cod = (getattr(prod, "codigo", None) or "") if prod else ""
    desc = (getattr(prod, "descripcion", None) or "") if prod else ""
    grupo_id = prod.grupo_id if prod else None

    reg = PosKdsItemEliminado.objects.create(
        documento_id=item.documento_id,
        producto_grupo_id=grupo_id,
        producto_cod=str(cod)[:100],
        producto_desc=str(desc)[:500],
        cantidad=item.cantidad,
        observaciones=(observaciones or "")[:4000],
    )
    _enviar_ws_item_eliminado_kds(user, reg)
    return reg


def _enviar_ws_item_eliminado_kds(user, reg: PosKdsItemEliminado) -> None:
    empresa_id = getattr(user, "empresa_id", None)
    if not empresa_id:
        return
    doc = (
        Documento.objects.filter(pk=reg.documento_id)
        .only("prefijo", "numero_documento")
        .first()
    )
    if doc is None:
        return

    from ewoa.core.services.notification_service import (
        enviar_kds_item_eliminado_empresa,
    )

    enviar_kds_item_eliminado_empresa(
        empresa_id,
        documento_id=reg.documento_id,
        prefijo=doc.prefijo or "",
        numero_documento=doc.numero_documento,
        eliminado_id=reg.id,
        producto_cod=reg.producto_cod or "",
        producto_desc=reg.producto_desc or "",
        cantidad=str(reg.cantidad),
        observaciones=reg.observaciones or "",
    )
