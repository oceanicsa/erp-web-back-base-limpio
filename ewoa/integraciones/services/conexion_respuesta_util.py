"""
Persistir respuestas HTTP del partner (tamaño acotado).
"""

from __future__ import annotations

import copy
import json
from typing import Any

_MAX_EJECUCION_JSON = 65536
_MAX_ITEM_JSON = 16384
_MAX_ORIGEN_JSON = 8192


def empaquetar_respuesta_http(
    http_status: int,
    cuerpo: Any,
    *,
    max_bytes: int = _MAX_EJECUCION_JSON,
) -> dict[str, Any]:
    """
    Shape estable para API: status + cuerpo JSON o texto.
    """
    paquete: dict[str, Any] = {"http_status": int(http_status)}
    if cuerpo is None:
        paquete["cuerpo"] = None
        return paquete
    if isinstance(cuerpo, (dict, list)):
        serializado = json.dumps(cuerpo, ensure_ascii=False)
        if len(serializado.encode("utf-8")) <= max_bytes:
            paquete["cuerpo"] = cuerpo
            return paquete
        paquete["cuerpo"] = None
        paquete["cuerpo_truncado"] = serializado[: max_bytes // 2]
        paquete["truncado"] = True
        return paquete
    texto = str(cuerpo)
    if len(texto.encode("utf-8")) <= max_bytes:
        paquete["cuerpo_texto"] = texto
        return paquete
    paquete["cuerpo_texto"] = texto[: max_bytes // 2]
    paquete["truncado"] = True
    return paquete


def recortar_datos_origen(raw: Any) -> dict[str, Any] | list[Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, (dict, list)):
        return {"valor": str(raw)[:500]}
    clon = copy.deepcopy(raw)
    serializado = json.dumps(clon, ensure_ascii=False)
    if len(serializado.encode("utf-8")) <= _MAX_ORIGEN_JSON:
        return clon
    return {
        "_truncado": True,
        "vista_previa": serializado[: _MAX_ORIGEN_JSON // 2],
    }
