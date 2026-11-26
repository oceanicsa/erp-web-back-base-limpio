"""
Registro de handlers por operación.
"""

from __future__ import annotations

from typing import Dict

from ewoa.integraciones.services.handlers.base import IntegracionOperacionHandler
from ewoa.integraciones.services.handlers.documentos_crear import DocumentosCrearHandler
from ewoa.integraciones.services.handlers.productos_crear import ProductosCrearHandler
from ewoa.integraciones.services.handlers.recibos_caja_crear import (
    RecibosCajaCrearHandler,
)
from ewoa.integraciones.services.handlers.terceros_crear import TercerosCrearHandler

_HANDLERS: Dict[str, IntegracionOperacionHandler] = {}


def registrar_handlers() -> None:
    for handler in (
        DocumentosCrearHandler(),
        TercerosCrearHandler(),
        ProductosCrearHandler(),
        RecibosCajaCrearHandler(),
    ):
        _HANDLERS[handler.operacion] = handler


def obtener_handler(operacion: str) -> IntegracionOperacionHandler | None:
    return _HANDLERS.get(operacion)
