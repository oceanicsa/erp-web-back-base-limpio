"""Utilidades — naturaleza débito/crédito en asientos contables."""

from __future__ import annotations

from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices


def naturaleza_opuesta(naturaleza: str) -> str:
    """Devuelve la naturaleza contraria (D ↔ C). Otros valores se dejan igual."""
    if naturaleza == DebitoCreditoChoices.DEBITO:
        return DebitoCreditoChoices.CREDITO
    if naturaleza == DebitoCreditoChoices.CREDITO:
        return DebitoCreditoChoices.DEBITO
    return naturaleza
