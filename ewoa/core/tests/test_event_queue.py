"""Pruebas del bus de eventos Redis (HU-CTB-002 F0)."""

from __future__ import annotations

import uuid
from unittest.mock import patch

import pytest

from ewoa.core.queue import (
    EventConsumer,
    EventEnvelope,
    EventPublisher,
    EventQueueConnectionError,
    ping_events_redis,
    reset_events_redis_client,
)


def _unique_stream() -> str:
    return f"test_erp_events_{uuid.uuid4().hex}"


@pytest.fixture(autouse=True)
def _reset_redis_client():
    reset_events_redis_client()
    yield
    reset_events_redis_client()


@pytest.fixture
def require_events_redis():
    try:
        ping_events_redis()
    except EventQueueConnectionError as exc:
        pytest.skip(f"Redis de eventos no disponible: {exc}")


@pytest.mark.contabilidad_puente
class TestEventEnvelope:
    def test_create_y_serializacion_redonda(self):
        envelope = EventEnvelope.create(
            "test.ping",
            tenant_id=7,
            payload={"origen": "inventory", "documento_id": 99},
            correlation_id="corr-abc",
        )
        restored = EventEnvelope.from_stream_fields(envelope.to_stream_fields())
        assert restored.event_type == "test.ping"
        assert restored.tenant_id == 7
        assert restored.correlation_id == "corr-abc"
        assert restored.payload == {"origen": "inventory", "documento_id": 99}

    def test_event_type_requerido(self):
        with pytest.raises(ValueError, match="event_type"):
            EventEnvelope.create("", tenant_id=1)

    def test_tenant_id_positivo(self):
        with pytest.raises(ValueError, match="tenant_id"):
            EventEnvelope.create("test.ping", tenant_id=0)


@pytest.mark.contabilidad_puente
class TestEventQueueRedis:
    def test_ping_redis(self, require_events_redis):
        ping_events_redis()

    def test_publicar_y_consumir(self, require_events_redis):
        stream = _unique_stream()
        group = f"grp_{uuid.uuid4().hex[:8]}"
        consumer = "worker-test"
        envelope = EventEnvelope.create(
            "test.ping",
            tenant_id=42,
            payload={"k": "v"},
            correlation_id="pub-consume-1",
        )

        message_id = EventPublisher.publish(stream, envelope)
        assert message_id

        received: list[EventEnvelope] = []

        def handler(env: EventEnvelope) -> None:
            received.append(env)

        processed = EventConsumer.process_batch(
            stream,
            group,
            consumer,
            handler,
            count=10,
            block_ms=1000,
        )

        assert processed == 1
        assert len(received) == 1
        assert received[0].correlation_id == "pub-consume-1"
        assert received[0].payload == {"k": "v"}

    def test_dos_mensajes_mismo_correlation_id(self, require_events_redis):
        """La cola no deduplica; idempotencia es responsabilidad del consumidor."""
        stream = _unique_stream()
        group = f"grp_{uuid.uuid4().hex[:8]}"
        corr = "dup-corr"
        for _ in range(2):
            EventPublisher.publish(
                stream,
                EventEnvelope.create("test.ping", tenant_id=1, correlation_id=corr),
            )

        count = 0

        def handler(_env: EventEnvelope) -> None:
            nonlocal count
            count += 1

        assert (
            EventConsumer.process_batch(
                stream, group, "c1", handler, count=10, block_ms=1000
            )
            == 2
        )
        assert count == 2

    def test_publish_on_commit_ejecuta_tras_callback(self, require_events_redis):
        stream = _unique_stream()
        group = f"grp_{uuid.uuid4().hex[:8]}"
        envelope = EventEnvelope.create(
            "test.on_commit",
            tenant_id=3,
            correlation_id="on-commit-1",
        )
        callbacks: list = []

        def capture_on_commit(func):
            callbacks.append(func)

        with patch("django.db.transaction.on_commit", side_effect=capture_on_commit):
            EventPublisher.publish_on_commit(stream, envelope)

        assert len(callbacks) == 1
        callbacks[0]()

        received: list[EventEnvelope] = []

        def handler(env: EventEnvelope) -> None:
            received.append(env)

        assert (
            EventConsumer.process_batch(
                stream, group, "c-commit", handler, count=5, block_ms=1000
            )
            == 1
        )
        assert received[0].correlation_id == "on-commit-1"

    def test_handler_con_error_no_hace_ack(self, require_events_redis):
        stream = _unique_stream()
        group = f"grp_{uuid.uuid4().hex[:8]}"
        EventPublisher.publish(
            stream,
            EventEnvelope.create("test.fail", tenant_id=1, correlation_id="fail-1"),
        )

        def failing_handler(_env: EventEnvelope) -> None:
            raise RuntimeError("fallo simulado")

        assert (
            EventConsumer.process_batch(
                stream, group, "c-fail", failing_handler, count=5, block_ms=500
            )
            == 0
        )

        pending = EventConsumer.read_pending(stream, group, "c-fail", count=5)
        assert len(pending) == 1
        assert pending[0].envelope.correlation_id == "fail-1"

        EventConsumer.ack(stream, group, pending[0].message_id)
        assert EventConsumer.read_pending(stream, group, "c-fail", count=5) == []
