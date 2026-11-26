"""Recibos POS (ingreso/egreso): compatibilidad de imports.

La definición canónica vive en ``recibos_ingreso_egreso`` (modelo alineado a BD,
consecutivos y CreateUpdateMixin). Este módulo solo reexporta para evitar una
segunda definición ORM sobre las mismas tablas.
"""

from __future__ import annotations

from .recibos_ingreso_egreso import PosReciboEgreso, PosReciboIngreso

__all__ = ["PosReciboEgreso", "PosReciboIngreso"]
