"""
Handler recibos_caja.crear.
"""

from __future__ import annotations

from typing import Any

from ewoa.integraciones.constants import OPERACION_RECIBOS_CAJA_CREAR
from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.models.mensaje import IntegracionMensaje
from ewoa.integraciones.services.handlers.base import IntegracionOperacionHandler
from ewoa.integraciones.services.handlers.cliente_mensaje import (
    cliente_activo_para_mensaje,
)
from ewoa.integraciones.services.integracion_entrada_recibo_service import (
    IntegracionEntradaReciboService,
)


class RecibosCajaCrearHandler(IntegracionOperacionHandler):
    operacion = OPERACION_RECIBOS_CAJA_CREAR

    def aplicar(
        self, mensaje: IntegracionMensaje, *, empresa_id: int
    ) -> dict[str, Any]:
        recibos = (mensaje.payload or {}).get("recibos_caja")
        if not isinstance(recibos, list) or not recibos:
            raise IntegracionNegocioError("Payload sin recibos_caja")

        cliente = cliente_activo_para_mensaje(mensaje, empresa_id=empresa_id)

        return IntegracionEntradaReciboService.aplicar_mensaje(
            cliente=cliente,
            llave_idempotencia=mensaje.llave_idempotencia,
            recibos=recibos,
        )
