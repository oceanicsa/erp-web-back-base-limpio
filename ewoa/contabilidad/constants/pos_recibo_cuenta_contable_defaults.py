"""Plantillas de cuentas contrapartida para recibos POS (HU-CTB-002 F6)."""

from __future__ import annotations

from ewoa.contabilidad.models.pos_recibo_cuenta_contable import (
    TipoReciboPosCuentaContableChoices,
)

# Código PUC → descripción de referencia en PUC.csv
POS_RECIBO_CUENTA_CONTABLE_DEFAULTS: tuple[tuple[int, str], ...] = (
    (
        TipoReciboPosCuentaContableChoices.INGRESO,
        "429533",
    ),  # MULTAS Y RECARGOS / otros ingresos operacionales
    (
        TipoReciboPosCuentaContableChoices.EGRESO,
        "519595",
    ),  # OTROS (gastos diversos)
)
