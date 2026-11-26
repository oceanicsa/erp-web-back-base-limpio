"""
Handler terceros.crear.
"""

from __future__ import annotations

from typing import Any

from ewoa.integraciones.constants import OPERACION_TERCEROS_CREAR
from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.models.mensaje import IntegracionMensaje
from ewoa.integraciones.services.handlers.base import IntegracionOperacionHandler
from ewoa.integraciones.services.handlers.cliente_mensaje import (
    cliente_activo_para_mensaje,
)
from ewoa.integraciones.services.integracion_entrada_tercero_service import (
    IntegracionEntradaTerceroService,
)


class TercerosCrearHandler(IntegracionOperacionHandler):
    operacion = OPERACION_TERCEROS_CREAR

    def aplicar(
        self, mensaje: IntegracionMensaje, *, empresa_id: int
    ) -> dict[str, Any]:
        terceros = (mensaje.payload or {}).get("terceros")
        if not isinstance(terceros, list) or not terceros:
            raise IntegracionNegocioError("Payload sin terceros")

        cliente = cliente_activo_para_mensaje(mensaje, empresa_id=empresa_id)

        return IntegracionEntradaTerceroService.aplicar_mensaje(
            cliente=cliente,
            llave_idempotencia=mensaje.llave_idempotencia,
            terceros=terceros,
        )
