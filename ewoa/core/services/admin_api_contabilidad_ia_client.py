"""On-prem: sin cupos contabilidad IA desde admin."""

from typing import Optional


def get_empresa_contabilidad_ia_cupo(_empresa_id: int, **_kw) -> Optional[dict]:
    return {"activo": True, "limite": None}