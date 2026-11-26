"""Tipos compartidos para el pipeline de correo factura compra."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional


@dataclass
class CorreoAdjunto:
    nombre: str
    contenido: bytes
    content_type: str
    uid: str = ""


@dataclass
class CorreoEntrante:
    message_id: str
    remitente: str
    asunto: str
    fecha: Optional[datetime]
    adjuntos: List[CorreoAdjunto] = field(default_factory=list)
    uid: str = ""
