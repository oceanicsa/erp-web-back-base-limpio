"""Adaptador mínimo para payloads dict → DocumentoService / DocumentoItemService."""

from __future__ import annotations

from typing import Any, Dict


class DocumentoPayloadSerializer:
    def __init__(self, data: Dict[str, Any]):
        self.initial_data = data
