"""
Cola PrintBridge: reenvío WS sin repetir jobs sent antiguos.
"""

from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from ewoa.pos.models.print_bridge import PrintBridgeAgente, PrintBridgeJob
from ewoa.pos.services.print_bridge_jobs import (
    list_pending_jobs,
    repush_pending_jobs_for_agent,
)


@pytest.mark.django_db
@patch("ewoa.pos.services.print_bridge_jobs._push_job_to_agent")
def test_repush_expira_sent_viejo_y_solo_reenvia_cola_reciente(mock_push):
    agente = PrintBridgeAgente.objects.create(nombre_equipo="test-pc")
    stale = PrintBridgeJob.objects.create(
        agente=agente,
        content_base64="YQ==",
        estado=PrintBridgeJob.ESTADO_SENT,
    )
    PrintBridgeJob.objects.filter(pk=stale.pk).update(
        updated_at=timezone.now() - timedelta(hours=2)
    )
    queued = PrintBridgeJob.objects.create(
        agente=agente,
        content_base64="Yg==",
        estado=PrintBridgeJob.ESTADO_QUEUED,
    )

    count = repush_pending_jobs_for_agent(agente)

    assert count == 1
    mock_push.assert_called_once()
    assert mock_push.call_args[0][0].pk == queued.pk
    stale.refresh_from_db()
    assert stale.estado == PrintBridgeJob.ESTADO_FAILED


@pytest.mark.django_db
def test_list_pending_no_incluye_sent_antiguo():
    agente = PrintBridgeAgente.objects.create(nombre_equipo="test-pc-2")
    stale = PrintBridgeJob.objects.create(
        agente=agente,
        content_base64="YQ==",
        estado=PrintBridgeJob.ESTADO_SENT,
    )
    PrintBridgeJob.objects.filter(pk=stale.pk).update(
        updated_at=timezone.now() - timedelta(hours=2)
    )
    PrintBridgeJob.objects.create(
        agente=agente,
        content_base64="Yg==",
        estado=PrintBridgeJob.ESTADO_QUEUED,
    )

    jobs = list_pending_jobs(agente)

    assert len(jobs) == 1
    stale.refresh_from_db()
    assert stale.estado == PrintBridgeJob.ESTADO_FAILED
