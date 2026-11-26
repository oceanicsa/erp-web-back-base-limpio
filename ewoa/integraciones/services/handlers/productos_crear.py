"""
Handler productos.crear.
"""

from __future__ import annotations

from typing import Any

from ewoa.integraciones.constants import OPERACION_PRODUCTOS_CREAR
from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.models.mensaje import IntegracionMensaje
from ewoa.integraciones.services.handlers.base import IntegracionOperacionHandler
from ewoa.integraciones.services.handlers.cliente_mensaje import (
    cliente_activo_para_mensaje,
)
from ewoa.integraciones.services.integracion_entrada_producto_service import (
    IntegracionEntradaProductoService,
)


class ProductosCrearHandler(IntegracionOperacionHandler):
    operacion = OPERACION_PRODUCTOS_CREAR

    def aplicar(
        self, mensaje: IntegracionMensaje, *, empresa_id: int
    ) -> dict[str, Any]:
        productos = (mensaje.payload or {}).get("productos")
        if not isinstance(productos, list) or not productos:
            raise IntegracionNegocioError("Payload sin productos")

        cliente = cliente_activo_para_mensaje(mensaje, empresa_id=empresa_id)

        return IntegracionEntradaProductoService.aplicar_mensaje(
            cliente=cliente,
            llave_idempotencia=mensaje.llave_idempotencia,
            productos=productos,
        )
