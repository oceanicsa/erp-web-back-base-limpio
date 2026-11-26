"""Helpers de interfaz contabilidad en recibos POS (HU-CTB-002 F6)."""

from __future__ import annotations

from decimal import Decimal

from django.utils.translation import gettext as _

from ewoa.contabilidad.constants.eventos_contabilidad import (
    TIPO_RECIBO_POS_EGRESO,
    TIPO_RECIBO_POS_INGRESO,
)
from ewoa.pos.models.recibos_ingreso_egreso import PosReciboEgreso, PosReciboIngreso


def pos_recibo_tiene_movimiento_contable(recibo) -> bool:
    return Decimal(recibo.valor or 0) > 0


def pos_recibo_contabiliza(recibo) -> bool:
    if recibo.anulado:
        return False
    if not pos_recibo_tiene_movimiento_contable(recibo):
        return False
    if recibo.forma_de_pago_id is None:
        return False
    return True


def tipo_recibo_pos_payload(recibo) -> str:
    if isinstance(recibo, PosReciboIngreso):
        return TIPO_RECIBO_POS_INGRESO
    if isinstance(recibo, PosReciboEgreso):
        return TIPO_RECIBO_POS_EGRESO
    raise ValueError(_("Recibo POS no reconocido"))
