"""Contrato de handlers de operaciones."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ewoa.integraciones.models.mensaje import IntegracionMensaje


class IntegracionOperacionHandler(ABC):
    operacion: str

    @abstractmethod
    def aplicar(self, mensaje: IntegracionMensaje, *, empresa_id: int) -> dict[str, Any]:
        """Devuelve resultado_extra para guardar en el mensaje."""
