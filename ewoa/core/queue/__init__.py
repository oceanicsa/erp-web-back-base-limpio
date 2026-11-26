"""
Bus de eventos genérico (Redis Streams) — HU-CTB-002 F0.

Uso típico::

    from ewoa.core.queue import EventEnvelope, EventPublisher, EventConsumer

    envelope = EventEnvelope.create(
        "contabilizar.documento",
        tenant_id=42,
        payload={"origen": "inventory", "documento_id": 1001},
    )
    EventPublisher.publish_on_commit("erp_events:contabilidad", envelope)
"""

from ewoa.core.queue.client import (
    default_stream_name,
    get_events_redis,
    ping_events_redis,
    reset_events_redis_client,
)
from ewoa.core.queue.consumer import EventConsumer, StreamMessage
from ewoa.core.queue.envelope import EventEnvelope
from ewoa.core.queue.exceptions import (
    EventQueueConnectionError,
    EventQueueConsumeError,
    EventQueueError,
    EventQueuePublishError,
)
from ewoa.core.queue.outbox import EventOutboxService
from ewoa.core.queue.publisher import EventPublisher

__all__ = [
    "EventConsumer",
    "EventEnvelope",
    "EventOutboxService",
    "EventPublisher",
    "EventQueueConnectionError",
    "EventQueueConsumeError",
    "EventQueueError",
    "EventQueuePublishError",
    "StreamMessage",
    "default_stream_name",
    "get_events_redis",
    "ping_events_redis",
    "reset_events_redis_client",
]
