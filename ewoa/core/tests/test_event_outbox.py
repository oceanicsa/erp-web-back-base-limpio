"""Pruebas del outbox persistente de eventos (HU-CTB-002)."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue import EventEnvelope, EventOutboxService
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.core.queue.exceptions import EventQueuePublishError


@pytest.fixture
def on_commit_flush():
    """Captura ``on_commit`` y expone ``flush()`` para ejecutarlos en el test."""
    callbacks: list = []

    def _capture(func):
        callbacks.append(func)

    def _flush():
        pending = list(callbacks)
        callbacks.clear()
        for callback in pending:
            callback()

    with patch("django.db.transaction.on_commit", side_effect=_capture):
        yield _flush


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestEventOutboxService:
    def test_registrar_crea_fila_y_publica_tras_commit(self, on_commit_flush):
        envelope = EventEnvelope.create(
            "test.ping",
            tenant_id=9,
            payload={"origen": "inventory", "documento_id": 55},
            correlation_id="corr-outbox-1",
        )

        with patch(
            "ewoa.core.queue.outbox.EventPublisher.publish",
            return_value="1700000000000-0",
        ) as mock_publish:
            evento = EventOutboxService.registrar_y_publicar_on_commit(
                "erp_events:test",
                envelope,
                dominio=DOMINIO_CONTABILIDAD,
                origen="inventory",
                referencia_id=55,
            )
            on_commit_flush()

        evento.refresh_from_db()
        assert evento.dominio == DOMINIO_CONTABILIDAD
        assert evento.origen == "inventory"
        assert evento.referencia_id == 55
        assert evento.estado == EstadoEventoColaChoices.PUBLICADO
        assert evento.redis_message_id == "1700000000000-0"
        assert evento.publicado_en is not None
        mock_publish.assert_called_once()

    def test_fallo_redis_marca_publicacion_fallida(self, on_commit_flush):
        envelope = EventEnvelope.create(
            "test.fail",
            tenant_id=3,
            payload={"origen": "cxc"},
            correlation_id="corr-outbox-fail",
        )

        with patch(
            "ewoa.core.queue.outbox.EventPublisher.publish",
            side_effect=EventQueuePublishError("redis caído"),
        ):
            evento = EventOutboxService.registrar_y_publicar_on_commit(
                "erp_events:test",
                envelope,
                dominio=DOMINIO_CONTABILIDAD,
            )
            on_commit_flush()

        evento.refresh_from_db()
        assert evento.estado == EstadoEventoColaChoices.PUBLICACION_FALLIDA
        assert "redis" in evento.ultimo_error.lower()

    def test_correlation_id_idempotente_por_tenant(self, on_commit_flush):
        envelope = EventEnvelope.create(
            "test.dup",
            tenant_id=1,
            correlation_id="corr-dup",
        )
        with patch(
            "ewoa.core.queue.outbox.EventPublisher.publish",
            return_value="1700000000002-0",
        ):
            evento1 = EventOutboxService.registrar_y_publicar_on_commit(
                "s1",
                envelope,
                dominio=DOMINIO_CONTABILIDAD,
            )
            evento2 = EventOutboxService.registrar_y_publicar_on_commit(
                "s1",
                envelope,
                dominio=DOMINIO_CONTABILIDAD,
            )
            on_commit_flush()

        assert evento1.pk == evento2.pk
        assert EventoCola.objects.filter(correlation_id="corr-dup").count() == 1

    def test_reencolar_tras_completado_reusa_fila(self, on_commit_flush):
        envelope = EventEnvelope.create(
            "contabilizar.documento",
            tenant_id=7,
            payload={"origen": "inventory", "documento_id": 4669},
            correlation_id="inv-doc-4669-pagar",
        )
        evento_prev = EventoCola.objects.create(
            dominio=DOMINIO_CONTABILIDAD,
            event_type="contabilizar.documento",
            tenant_id=7,
            correlation_id="inv-doc-4669-pagar",
            stream="erp_events:contabilidad",
            payload={"origen": "inventory", "documento_id": 4669},
            origen="inventory",
            referencia_id=4669,
            estado=EstadoEventoColaChoices.COMPLETADO,
        )
        with patch(
            "ewoa.core.queue.outbox.EventPublisher.publish",
            return_value="1700000000003-0",
        ) as mock_publish:
            evento = EventOutboxService.registrar_y_publicar_on_commit(
                "erp_events:contabilidad",
                envelope,
                dominio=DOMINIO_CONTABILIDAD,
                origen="inventory",
                referencia_id=4669,
            )
            on_commit_flush()

        assert evento.pk == evento_prev.pk
        evento.refresh_from_db()
        assert evento.estado == EstadoEventoColaChoices.PUBLICADO
        assert EventoCola.objects.filter(correlation_id="inv-doc-4669-pagar").count() == 1
        mock_publish.assert_called_once()

    def test_marcar_completado_y_error(self):
        evento = EventoCola.objects.create(
            dominio=DOMINIO_CONTABILIDAD,
            event_type="test.evt",
            tenant_id=2,
            correlation_id="corr-estados",
            stream="erp_events:test",
            estado=EstadoEventoColaChoices.PUBLICADO,
        )
        assert EventOutboxService.marcar_procesando(evento.pk) is True
        evento.refresh_from_db()
        assert evento.estado == EstadoEventoColaChoices.PROCESANDO

        res_error = EventOutboxService.marcar_error(evento.pk, "cuenta no configurada")
        assert res_error["intentos"] == 1
        evento.refresh_from_db()
        assert evento.estado == EstadoEventoColaChoices.ERROR

        assert EventOutboxService.marcar_completado(evento.pk) is True
        evento.refresh_from_db()
        assert evento.estado == EstadoEventoColaChoices.COMPLETADO
        assert evento.procesado_en is not None

    def test_reintentar_publicacion_tras_fallo(self):
        evento = EventoCola.objects.create(
            dominio=DOMINIO_CONTABILIDAD,
            event_type="test.retry",
            tenant_id=4,
            correlation_id="corr-retry",
            stream="erp_events:test",
            payload={"origen": "inventory", "documento_id": 1},
            estado=EstadoEventoColaChoices.PUBLICACION_FALLIDA,
            ultimo_error="fallo previo",
        )
        with patch(
            "ewoa.core.queue.outbox.EventPublisher.publish",
            return_value="1700000000001-0",
        ):
            result = EventOutboxService.reintentar_publicacion(evento.pk)

        evento.refresh_from_db()
        assert result["reintentado"] is True
        assert evento.estado == EstadoEventoColaChoices.PUBLICADO
        assert evento.redis_message_id == "1700000000001-0"

    def test_registrar_fallo_encolado_persiste_error(self):
        envelope = EventEnvelope.create(
            "contabilizar.documento",
            tenant_id=13,
            payload={"origen": "inventory", "documento_id": 99},
            correlation_id="corr-fallo-encolado",
        )
        evento = EventOutboxService.registrar_fallo_encolado(
            stream="erp_events:contabilidad",
            envelope=envelope,
            dominio=DOMINIO_CONTABILIDAD,
            origen="inventory",
            referencia_id=99,
            error="redis no disponible",
        )
        assert evento is not None
        assert evento.estado == EstadoEventoColaChoices.PUBLICACION_FALLIDA
        assert "redis" in evento.ultimo_error.lower()
