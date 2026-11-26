"""Sobre de evento mínimo para Redis Streams."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

_PAYLOAD_EMPTY: dict[str, Any] = {}


@dataclass(frozen=True)
class EventEnvelope:
    """
    Mensaje genérico del bus de eventos.

    Campos de primer nivel para routing; ``payload`` solo datos mínimos
    (el consumidor debe releer el agregado en BD — CA-03).
    """

    event_type: str
    tenant_id: int
    payload: dict[str, Any] = field(default_factory=dict)
    correlation_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @classmethod
    def create(
        cls,
        event_type: str,
        tenant_id: int,
        payload: dict[str, Any] | None = None,
        *,
        correlation_id: str | None = None,
        created_at: datetime | None = None,
    ) -> EventEnvelope:
        """Factory con validación mínima."""
        if not event_type or not str(event_type).strip():
            raise ValueError("event_type es requerido")
        if tenant_id is None or int(tenant_id) < 1:
            raise ValueError("tenant_id debe ser un entero positivo")
        return cls(
            event_type=str(event_type).strip(),
            tenant_id=int(tenant_id),
            payload=dict(payload or _PAYLOAD_EMPTY),
            correlation_id=correlation_id or str(uuid.uuid4()),
            created_at=created_at or datetime.now(timezone.utc),
        )

    def to_stream_fields(self) -> dict[str, str]:
        """Serializa a campos string para ``XADD``."""
        created = self.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        return {
            "event_type": self.event_type,
            "tenant_id": str(self.tenant_id),
            "correlation_id": self.correlation_id,
            "created_at": created.isoformat(),
            "payload": json.dumps(self.payload, ensure_ascii=False, default=str),
        }

    @classmethod
    def from_stream_fields(cls, fields: dict[str, str]) -> EventEnvelope:
        """Reconstruye desde campos devueltos por ``XREADGROUP``."""
        raw_payload = fields.get("payload") or "{}"
        try:
            payload = json.loads(raw_payload)
        except (TypeError, json.JSONDecodeError):
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        created_raw = fields.get("created_at") or ""
        try:
            created_at = datetime.fromisoformat(created_raw.replace("Z", "+00:00"))
        except ValueError:
            created_at = datetime.now(timezone.utc)
        return cls(
            event_type=str(fields.get("event_type") or ""),
            tenant_id=int(fields.get("tenant_id") or 0),
            payload=payload,
            correlation_id=str(fields.get("correlation_id") or ""),
            created_at=created_at,
        )
