"""On-prem: configuración soporte IA local."""

from __future__ import annotations

from typing import Optional


def get_soporte_ia_config(**_kw) -> Optional[dict]:
    return {"activo": False}


def get_empresa_soporte_ia_cupo(_empresa_id: int, **_kw) -> Optional[dict]:
    return {"activo": False, "limite": None, "consumo": 0}