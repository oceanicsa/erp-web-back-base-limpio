"""Marcas dead_db_schema: memoria local vs Redis compartido."""

from unittest.mock import patch

import pytest

from ewoa.core.dead_db_registry import (
    _dead_db_schemas,
    _dead_db_lock,
    clear_db_schema_dead,
    is_db_schema_dead,
    mark_db_schema_dead,
)


@pytest.fixture(autouse=True)
def _limpiar_marcas_dead():
    with _dead_db_lock:
        _dead_db_schemas.clear()
    yield
    with _dead_db_lock:
        _dead_db_schemas.clear()


def test_local_dead_sin_redis_se_descarta():
    schema = "s_test_local_only"
    with _dead_db_lock:
        _dead_db_schemas.add(schema)
    with patch(
        "ewoa.core.dead_db_registry._dead_mark_in_shared_cache",
        return_value=False,
    ):
        assert is_db_schema_dead(schema) is False
    with _dead_db_lock:
        assert schema not in _dead_db_schemas


def test_redis_dead_sincroniza_local():
    schema = "s_test_redis"
    with patch(
        "ewoa.core.dead_db_registry._dead_mark_in_shared_cache",
        return_value=True,
    ):
        assert is_db_schema_dead(schema) is True
    with _dead_db_lock:
        assert schema in _dead_db_schemas


def test_clear_quita_local_y_redis():
    schema = "s_test_clear"
    mark_db_schema_dead(schema)
    clear_db_schema_dead(schema)
    assert is_db_schema_dead(schema) is False
