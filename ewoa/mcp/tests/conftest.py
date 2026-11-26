"""Fixtures compartidas de tests MCP."""

import pytest
from django.core.cache import cache


@pytest.fixture(autouse=True)
def _limpiar_cache_mcp():
    """Evita que el throttle DCR/cupos de un test dispare 429 en el siguiente."""
    cache.clear()
    yield
    cache.clear()
