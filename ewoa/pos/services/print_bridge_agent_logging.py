"""
Logs diagnóstico agente PrintBridge (empresa en 400/401).
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def agent_uuid_from_body(data: dict | None) -> str:
    if not data:
        return ""
    return str(data.get("agent_uuid") or "").strip()[:36]


def log_print_bridge_agent_denied(
    request,
    *,
    status_code: int,
    motivo: str,
    agent_uuid: str = "",
) -> None:
    empresa_id = getattr(request, "print_bridge_empresa_id", None)
    path = (getattr(request, "path", None) or "")[:96]
    uuid = (agent_uuid or "").strip()[:36] or "?"
    eid = empresa_id if empresa_id is not None else "?"
    logger.warning(
        "PrintBridge agente HTTP %s empresa_id=%s agent_uuid=%s path=%s motivo=%s",
        status_code,
        eid,
        uuid,
        path,
        (motivo or "")[:240],
    )
