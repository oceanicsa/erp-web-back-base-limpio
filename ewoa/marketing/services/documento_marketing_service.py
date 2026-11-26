"""Validaciones de documentos de venta para marketing."""

from __future__ import annotations

from typing import Optional

from ewoa.inventory.models.documentos import Documento


def validar_documento_de_tercero(
    documento_id: Optional[int],
    tercero_id: Optional[int],
) -> Optional[Documento]:
    if documento_id is None:
        return None

    documento = Documento.objects.filter(pk=documento_id).first()
    if documento is None:
        raise ValueError("El documento indicado no existe.")
    if tercero_id is not None and documento.tercero_id != int(tercero_id):
        raise ValueError("El documento no pertenece al tercero indicado.")
    return documento
