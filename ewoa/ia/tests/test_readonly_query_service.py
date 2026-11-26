from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from ewoa.ia.services.readonly_query_service import json_safe_value


def test_json_safe_value_converts_decimal_and_dates():
    uid = UUID("550e8400-e29b-41d4-a716-446655440000")
    payload = {
        "total": Decimal("1250000.50"),
        "fecha": date(2026, 5, 28),
        "ts": datetime(2026, 5, 28, 15, 30, 0),
        "id": uid,
        "filas": [[Decimal("10"), None]],
    }

    safe = json_safe_value(payload)

    assert safe["total"] == 1250000.5
    assert safe["fecha"] == "2026-05-28"
    assert safe["ts"] == "2026-05-28T15:30:00"
    assert safe["id"] == str(uid)
    assert safe["filas"] == [[10.0, None]]
