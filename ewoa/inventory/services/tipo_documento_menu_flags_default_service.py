"""
Flags de menú facturación por defecto (tenant nuevo sin proceso diario).
"""

from __future__ import annotations

from pathlib import Path

from django.db import connections

_SQL = (
    Path(__file__).resolve().parent.parent
    / "sql"
    / "seed_menu_facturacion_flags_default.sql"
)


def aplicar_menu_facturacion_flags_defecto(*, using: str = "default") -> None:
    """
    Activa Transacciones/accesos estándar (mismo criterio que migración 0121).
    """
    sql = _SQL.read_text(encoding="utf-8")
    with connections[using].cursor() as cursor:
        cursor.execute(sql)
