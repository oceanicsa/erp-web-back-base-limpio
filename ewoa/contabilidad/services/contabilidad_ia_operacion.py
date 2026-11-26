"""
Operación contable IA para documentos de inventario.
"""

from __future__ import annotations

from ewoa.contabilidad.services.motor_reglas_contables.contexto_motor_inventario import (  # noqa: E501
    ContextoMotorInventario,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants


def resolver_operacion_contabilidad_ia(ctx: ContextoMotorInventario) -> str:
    if ctx.es_modo_gasto:
        return "gasto_servicio"
    if ctx.lineas_af and not ctx.items:
        return "compra_activo"
    clase = ctx.clase_documento
    if clase in TipoDocumentoConstants.get_clases_venta():
        return "venta"
    if clase in TipoDocumentoConstants.get_clases_compra():
        return "compra_inventario"
    return "otro"
