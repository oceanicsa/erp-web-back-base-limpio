"""
Cola de trabajos PrintBridge y push WebSocket.
"""

from __future__ import annotations

import base64
import logging
from datetime import timedelta
from typing import Any

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.core.cache import cache
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _

from ewoa.pos.models.print_bridge import (
    PrintBridgeAgente,
    PrintBridgeImpresora,
    PrintBridgeJob,
)

logger = logging.getLogger(__name__)

MAX_JOB_BYTES = 512 * 1024
# Sin ACK → failed; reenvío WS usa la misma ventana (evita sent colgado >5 min).
SENT_STALE_AFTER = timedelta(minutes=15)
HEARTBEAT_REPUSH_SECONDS = 15
STALE_SENT_ERROR = "Expirado sin confirmación del agente (PrintBridge)."


def sync_agent_printers(
    agente: PrintBridgeAgente,
    printers: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for item in printers or []:
        local_id = str(item.get("local_printer_id") or item.get("id") or "").strip()
        if not local_id or local_id in seen:
            continue
        seen.add(local_id)
        nombre = str(item.get("name") or item.get("nombre") or local_id)[:300]
        desc = str(item.get("description") or item.get("descripcion") or "")[:500]
        row, _ = PrintBridgeImpresora.objects.update_or_create(
            agente=agente,
            local_printer_id=local_id,
            defaults={
                "nombre": nombre,
                "descripcion": desc,
                "activa": True,
            },
        )
        result.append(
            {
                "id": row.id,
                "local_printer_id": row.local_printer_id,
                "nombre": row.nombre,
            }
        )
    PrintBridgeImpresora.objects.filter(agente=agente).exclude(
        local_printer_id__in=seen
    ).update(activa=False)
    return result


def enqueue_raw_job(
    agente: PrintBridgeAgente,
    *,
    impresora: PrintBridgeImpresora | None,
    ticket_bytes: bytes,
    titulo: str = "Oceanic POS",
    documento_id: int | None = None,
    tipo: str = "raw",
) -> PrintBridgeJob:
    if len(ticket_bytes) > MAX_JOB_BYTES:
        raise ValueError(_("Ticket demasiado grande para PrintBridge."))
    job = PrintBridgeJob.objects.create(
        agente=agente,
        impresora=impresora,
        titulo=(titulo or "Oceanic POS")[:200],
        content_base64=base64.b64encode(ticket_bytes).decode("ascii"),
        documento_id=documento_id,
        tipo=tipo,
        estado=PrintBridgeJob.ESTADO_QUEUED,
    )
    _push_job_to_agent(job)
    return job


def _push_job_to_agent(job: PrintBridgeJob) -> None:
    channel_layer = get_channel_layer()
    if not channel_layer:
        logger.warning("PrintBridge: sin channel layer; job %s queda en cola.", job.pk)
        return
    agente = job.agente
    payload = {
        "type": "print_bridge.job",
        "job_id": job.id,
        "title": job.titulo,
        "content_base64": job.content_base64,
        "local_printer_id": (
            job.impresora.local_printer_id if job.impresora_id else None
        ),
        "printer_bridge_id": job.impresora_id,
    }
    try:
        async_to_sync(channel_layer.group_send)(
            agente.ws_group_name,
            payload,
        )
        job.estado = PrintBridgeJob.ESTADO_SENT
        job.save(update_fields=["estado", "updated_at"])
    except Exception as exc:
        logger.exception("PrintBridge push WS falló job=%s: %s", job.pk, exc)


def _fail_stale_sent_jobs(agente: PrintBridgeAgente) -> int:
    cutoff = timezone.now() - SENT_STALE_AFTER
    updated = PrintBridgeJob.objects.filter(
        agente=agente,
        estado=PrintBridgeJob.ESTADO_SENT,
        updated_at__lt=cutoff,
    ).update(
        estado=PrintBridgeJob.ESTADO_FAILED,
        error_message=STALE_SENT_ERROR[:2000],
        updated_at=timezone.now(),
    )
    if updated:
        logger.info(
            "PrintBridge expiró %s job(s) sent sin ACK agente=%s",
            updated,
            agente.agent_uuid,
        )
    return updated


def _ws_repush_queryset(agente: PrintBridgeAgente):
    """
    Reenvío WS: queued + sent aún vigentes (hasta expirar sin ACK).
    """
    sent_cutoff = timezone.now() - SENT_STALE_AFTER
    return (
        PrintBridgeJob.objects.filter(agente=agente)
        .filter(
            Q(estado=PrintBridgeJob.ESTADO_QUEUED)
            | Q(
                estado=PrintBridgeJob.ESTADO_SENT,
                created_at__gte=sent_cutoff,
            )
        )
        .select_related("impresora")
        .order_by("id")
    )


def list_pending_jobs(agente: PrintBridgeAgente) -> list[dict[str, Any]]:
    _fail_stale_sent_jobs(agente)
    qs = _ws_repush_queryset(agente)[:50]
    return [
        {
            "job_id": j.id,
            "title": j.titulo,
            "content_base64": j.content_base64,
            "local_printer_id": j.impresora.local_printer_id if j.impresora else None,
            "printer_bridge_id": j.impresora_id,
        }
        for j in qs
    ]


def ack_job(
    agente: PrintBridgeAgente,
    job_id: int,
    *,
    ok: bool,
    error_message: str = "",
) -> None:
    job = PrintBridgeJob.objects.filter(pk=job_id, agente=agente).first()
    if not job:
        return
    job.estado = PrintBridgeJob.ESTADO_DONE if ok else PrintBridgeJob.ESTADO_FAILED
    job.error_message = (error_message or "")[:2000]
    job.save(update_fields=["estado", "error_message", "updated_at"])


def repush_pending_jobs_for_agent(agente: PrintBridgeAgente) -> int:
    """
    Reenvía cola tras reconexión WS (solo queued + sent muy recientes).
    """
    _fail_stale_sent_jobs(agente)
    qs = _ws_repush_queryset(agente)[:50]
    count = 0
    for job in qs:
        _push_job_to_agent(job)
        count += 1
    if count:
        logger.info(
            "PrintBridge reenvío %s job(s) pendientes agente=%s",
            count,
            agente.agent_uuid,
        )
    return count


def agent_heartbeat(
    agente: PrintBridgeAgente,
    *,
    ip: str | None = None,
    repush_ws: bool = True,
) -> None:
    agente.ultimo_ping = timezone.now()
    if ip:
        agente.ultima_ip = ip
    agente.save(update_fields=["ultimo_ping", "ultima_ip", "updated_at"])
    if not repush_ws:
        return
    key = f"print_bridge_hb_repush:{agente.pk}"
    if cache.add(key, 1, timeout=HEARTBEAT_REPUSH_SECONDS):
        repush_pending_jobs_for_agent(agente)
