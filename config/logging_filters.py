"""Filtros de logging personalizados."""

import logging


class SkipVersionEndpointFilter(logging.Filter):
    """No registrar peticiones GET /api/version/get_version/ (health checks frecuentes)."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        if "/api/version/get_version/" in msg and "GET" in msg:
            return False
        return True
