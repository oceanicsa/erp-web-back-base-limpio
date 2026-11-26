"""
Handler documentos.crear — JSON sistext → DocumentoService.
"""

from __future__ import annotations

from typing import Any

from ewoa.integraciones.constants import OPERACION_DOCUMENTOS_CREAR
from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.models.mensaje import IntegracionMensaje
from ewoa.integraciones.services.handlers.base import IntegracionOperacionHandler
from ewoa.integraciones.services.handlers.cliente_mensaje import (
    cliente_activo_para_mensaje,
)
from ewoa.integraciones.services.sistext_documento_service import (
    SistextDocumentoService,
)


class DocumentosCrearHandler(IntegracionOperacionHandler):
    operacion = OPERACION_DOCUMENTOS_CREAR

    def aplicar(
        self, mensaje: IntegracionMensaje, *, empresa_id: int
    ) -> dict[str, Any]:
        documentos = (mensaje.payload or {}).get("documentos")
        if not isinstance(documentos, list) or not documentos:
            raise IntegracionNegocioError("Payload sin documentos")

        cliente = cliente_activo_para_mensaje(mensaje, empresa_id=empresa_id)

        return SistextDocumentoService.aplicar_mensaje(
            cliente=cliente,
            llave_idempotencia=mensaje.llave_idempotencia,
            documentos=documentos,
        )
