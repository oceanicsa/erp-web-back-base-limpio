"""Impresoras sincronizadas por agentes PrintBridge (wizard ERP)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.utils import timezone

from ewoa.pos.models.print_bridge import PrintBridgeAgente, PrintBridgeImpresora

ONLINE_THRESHOLD = timedelta(minutes=3)


def list_print_bridge_printers_for_wizard() -> list[dict[str, Any]]:
    now = timezone.now()
    qs = (
        PrintBridgeImpresora.objects.filter(
            activa=True,
            agente__estado=PrintBridgeAgente.ESTADO_ACTIVO,
        )
        .select_related("agente")
        .order_by("nombre")
    )
    out: list[dict[str, Any]] = []
    for row in qs:
        agente = row.agente
        online = bool(
            agente.ultimo_ping and (now - agente.ultimo_ping) <= ONLINE_THRESHOLD
        )
        out.append(
            {
                "id": row.pk,
                "name": row.nombre,
                "description": row.descripcion or row.nombre,
                "state": "online" if online else "offline",
                "computer": {
                    "name": agente.nombre_equipo or str(agente.agent_uuid)[:8],
                    "id": str(agente.agent_uuid),
                },
            }
        )
    return out
