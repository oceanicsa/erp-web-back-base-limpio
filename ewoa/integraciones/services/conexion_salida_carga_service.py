"""
Lee registros del tenant para envío salida (reutiliza proyección de salida GET).
"""

from __future__ import annotations

from typing import Any

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.integraciones.services.integracion_salida_service import (
    IntegracionSalidaService,
)

_MAX_REGISTROS = 500
_PAGE_SIZE = 100


def _params_desde_filtros_y_cursor(
    filtros: dict[str, Any] | None,
    cursor: dict[str, Any] | None,
    envio_alcance: str | None,
) -> dict[str, str]:
    params: dict[str, str] = {}
    for key, val in (filtros or {}).items():
        if val not in (None, ""):
            params[str(key)] = str(val)
    cur = cursor or {}
    alcance = envio_alcance or (filtros or {}).get("alcance_envio")
    if alcance != "completo":
        since = cur.get("updated_since") or cur.get("ultima_ejecucion")
        if since:
            params["updated_since"] = str(since)
    return params


def cargar_registros_para_envio(
    *,
    empresa_id: int,
    entidad: str,
    filtros: dict[str, Any] | None,
    cursor: dict[str, Any] | None,
    envio_alcance: str | None = None,
) -> list[dict[str, Any]]:
    empresa = SuscriptorEmpresa.objects.filter(pk=empresa_id).first()
    if empresa is None:
        return []
    params = _params_desde_filtros_y_cursor(filtros, cursor, envio_alcance)
    acumulado: list[dict[str, Any]] = []
    page = 1
    while len(acumulado) < _MAX_REGISTROS:
        params["page"] = str(page)
        params["pageSize"] = str(_PAGE_SIZE)
        lote = IntegracionSalidaService.listar(
            empresa=empresa,
            entidad=entidad,
            params=params,
        )
        filas = lote.get("data") or []
        if not filas:
            break
        acumulado.extend(filas)
        meta = lote.get("meta") or {}
        total_pages = int(meta.get("totalPages") or 1)
        if page >= total_pages:
            break
        page += 1
    return acumulado[:_MAX_REGISTROS]
