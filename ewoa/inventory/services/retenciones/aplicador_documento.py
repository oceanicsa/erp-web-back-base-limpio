# -*- coding: utf-8 -*-
"""Aplicador: escribe totales de retención en la cabecera del documento.

Contrato actual:
- ``tot_valor_retefuente`` / ``tot_valor_reteica`` son campos independientes;
  **no** recalculan ``tot_gran_total`` ni el neto a pagar.
- Solo se actualiza el concepto pasado (``None`` = no tocar ese campo).
- El asiento lo genera después ``terceros_reglas_v1`` leyendo esos totales.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from ewoa.inventory.models.documentos import Documento

_Q6 = Decimal("0.000001")


def _normalizar_monto(valor: Decimal, *, campo: str) -> Decimal:
    monto = Decimal(str(valor))
    if monto < 0:
        raise ValueError(f"{campo} no puede ser negativo: {monto}")
    return monto.quantize(_Q6, rounding=ROUND_HALF_UP)


class AplicadorRetencionDocumento:
    @staticmethod
    def aplicar(
        documento: Documento,
        *,
        tot_valor_retefuente: Optional[Decimal] = None,
        tot_valor_reteica: Optional[Decimal] = None,
    ) -> Documento:
        """
        Persiste solo los conceptos indicados (None = conservar cabecera).
        """
        update_fields: list[str] = []
        if tot_valor_retefuente is not None:
            documento.tot_valor_retefuente = _normalizar_monto(
                tot_valor_retefuente, campo="tot_valor_retefuente"
            )
            update_fields.append("tot_valor_retefuente")
        if tot_valor_reteica is not None:
            documento.tot_valor_reteica = _normalizar_monto(
                tot_valor_reteica, campo="tot_valor_reteica"
            )
            update_fields.append("tot_valor_reteica")
        if not update_fields:
            return documento
        update_fields.append("updated_at")
        documento.save(update_fields=update_fields)
        return documento
