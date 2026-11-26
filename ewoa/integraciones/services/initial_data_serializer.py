"""
Adaptador mínimo para servicios que esperan ``serializer.initial_data``.
"""

from __future__ import annotations

from typing import Any


class InitialDataSerializer:
    def __init__(self, data: dict[str, Any]) -> None:
        self.initial_data = data
