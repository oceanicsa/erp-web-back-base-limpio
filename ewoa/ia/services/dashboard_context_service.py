"""Contexto de dashboard consumido por acciones del ERP."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List

from ewoa.inventory.services.dashboard_service import DashboardService


class IaDashboardContextService:
    _BUILDERS = {
        "ventas_kpi": DashboardService.obtener_ventas_kpi,
        "inventario_kpi": DashboardService.obtener_inventario_kpi,
        "ventas_semana": DashboardService.obtener_ventas_semana,
    }

    @classmethod
    def available_indicators(cls) -> List[str]:
        return list(cls._BUILDERS.keys())

    @classmethod
    def normalize_indicators(cls, indicadores: Any = None) -> List[str]:
        if indicadores in (None, "", [], (), {}):
            return cls.available_indicators()

        raw_values: Iterable[Any]
        if isinstance(indicadores, str):
            raw_values = [item.strip() for item in indicadores.split(",")]
        elif isinstance(indicadores, (list, tuple, set)):
            raw_values = indicadores
        else:
            raise ValueError("indicadores debe ser string o lista")

        normalized = []
        invalid = []
        for raw in raw_values:
            key = str(raw or "").strip()
            if not key:
                continue
            if key not in cls._BUILDERS:
                invalid.append(key)
                continue
            if key not in normalized:
                normalized.append(key)

        if invalid:
            raise ValueError("indicadores no soportados: " + ", ".join(sorted(invalid)))
        if not normalized:
            return cls.available_indicators()
        return normalized

    @classmethod
    def build_snapshot(cls, *, indicadores: Any = None) -> Dict[str, Any]:
        try:
            snapshot = {}
            for indicator in cls.normalize_indicators(indicadores):
                snapshot[indicator] = cls._BUILDERS[indicator]()
            return snapshot
        except Exception as exc:
            return {"error": str(exc)}
