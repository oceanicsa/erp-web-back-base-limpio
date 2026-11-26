"""
Transporte de impresión POS: PrintBridge (impresión directa) o PrintNode.
"""

from __future__ import annotations

from typing import Any

from ewoa.core.services.impresion_directa_admin_service import (
    empresa_tiene_impresion_directa_admin,
)
from ewoa.pos.models.print_bridge import (
    PrintBridgeAgente,
    PrintBridgeImpresora,
)
from ewoa.pos.services.print_bridge_jobs import enqueue_raw_job
from ewoa.pos.services.print_bridge_auth import IMPRESION_DIRECTA_INACTIVA_MSG
from ewoa.pos.services.printnode_client import send_printnode_ticket


def uses_print_bridge(user) -> bool:
    empresa_id = getattr(user, "empresa_id", None)
    return empresa_tiene_impresion_directa_admin(empresa_id)


def resolve_print_bridge_impresora(
    impresora_id: int,
) -> tuple[PrintBridgeAgente, PrintBridgeImpresora]:
    row = (
        PrintBridgeImpresora.objects.select_related("agente")
        .filter(
            pk=int(impresora_id),
            activa=True,
            agente__estado=PrintBridgeAgente.ESTADO_ACTIVO,
        )
        .first()
    )
    if not row:
        raise ValueError(
            f"Impresora PrintBridge id={impresora_id} no encontrada o agente inactivo."
        )
    return row.agente, row


def send_pos_raw_ticket(
    user,
    printer_id: int,
    ticket_bytes: bytes,
    *,
    title: str = "POS Ticket",
    documento_id: int | None = None,
) -> Any:
    """
    Envía ESC/POS raw. Con add-on impresión directa → PrintBridge; si no → PrintNode.
    """
    pid = int(printer_id)
    empresa_id = getattr(user, "empresa_id", None)
    addon_activo = uses_print_bridge(user)
    if not addon_activo and PrintBridgeImpresora.objects.filter(pk=pid).exists():
        raise ValueError(IMPRESION_DIRECTA_INACTIVA_MSG)
    if addon_activo:
        agente, impresora = resolve_print_bridge_impresora(pid)
        job = enqueue_raw_job(
            agente,
            impresora=impresora,
            ticket_bytes=ticket_bytes,
            titulo=title,
            documento_id=documento_id,
        )
        return job.pk
    return send_printnode_ticket(pid, ticket_bytes, title=title)
