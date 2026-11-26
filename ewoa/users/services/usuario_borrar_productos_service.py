"""
Restricción de eliminación de productos en movimientos.
"""

from __future__ import annotations

from decimal import Decimal

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.users.services.usuario_restriccion_movimientos_base import (
    usuario_estandar_activo_con_flag,
)

_CLASES_LIMITAR_BORRAR = frozenset(
    {
        TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        TipoDocumentoConstants.CLASE_REMISION_VENTA,
    }
)


def usuario_limita_borrar_productos_facturas(user) -> bool:
    """
    True si el usuario no puede borrar productos de movimientos.
    """
    return usuario_estandar_activo_con_flag(user, "limitar_borrar_productos_facturas")


def documento_aplica_limitar_borrar_productos(documento) -> bool:
    """
    Solo factura de venta y remisión de venta.
    """
    tipo = getattr(documento, "tipo_de_documento", None)
    if tipo is None:
        return False
    return tipo.clase_documento in _CLASES_LIMITAR_BORRAR


def usuario_debe_bloquear_eliminar_o_reducir_item(user, documento) -> bool:
    return usuario_limita_borrar_productos_facturas(
        user
    ) and documento_aplica_limitar_borrar_productos(documento)


def cantidad_reducida(cantidad_antes: Decimal, cantidad_nueva: Decimal) -> bool:
    return cantidad_nueva < cantidad_antes
