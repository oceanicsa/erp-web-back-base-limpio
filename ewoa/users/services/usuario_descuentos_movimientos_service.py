"""
Restricción de descuentos en líneas de movimientos.
"""

from __future__ import annotations

from ewoa.users.services.usuario_restriccion_movimientos_base import (
    usuario_estandar_activo_con_flag,
)


def usuario_prohibe_descuentos_movimientos(user) -> bool:
    """
    True si el usuario no puede aplicar descuentos en movimientos.
    """
    return usuario_estandar_activo_con_flag(user, "prohibir_descuentos_movimientos")
