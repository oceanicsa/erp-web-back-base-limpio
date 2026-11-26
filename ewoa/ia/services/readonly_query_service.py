"""Ejecución de SQL de solo lectura en la BD de la empresa."""

from __future__ import annotations

import logging
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, Dict, List
from uuid import UUID

from django.contrib.auth.models import AbstractUser
from django.db import connections

from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.ia.errors.errores_ia import IaError
from ewoa.ia.services.sql_safety_service import IaSqlSafetyService

logger = logging.getLogger(__name__)

_STATEMENT_TIMEOUT_MS = 15000


def json_safe_value(value: Any) -> Any:
    """Convierte valores de filas SQL a tipos serializables en JSON."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, dict):
        return {k: json_safe_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe_value(v) for v in value]
    return str(value)


class IaReadonlyQueryService:
    @staticmethod
    def execute(user: AbstractUser, sql: str) -> Dict[str, Any]:
        safe_sql = IaSqlSafetyService.validate(sql)
        db_alias = resolve_tenant_db_alias(user)
        if db_alias not in connections:
            raise IaError(
                code="IA_006",
                message="No se pudo resolver la base de datos de la empresa.",
                solution="Verifique la empresa del usuario y la configuración multiempresa.",
                field="empresa",
                status_code=400,
            )

        connection = connections[db_alias]
        columnas: List[str] = []
        filas: List[List[Any]] = []

        with connection.cursor() as cursor:
            try:
                cursor.execute(f"SET LOCAL statement_timeout = {_STATEMENT_TIMEOUT_MS}")
            except Exception:
                logger.debug("statement_timeout no aplicado en %s", db_alias)
            cursor.execute(safe_sql)
            columnas = [col[0] for col in (cursor.description or [])]
            raw = cursor.fetchall()
            filas = [[json_safe_value(cell) for cell in row] for row in raw]

        return {
            "sql": safe_sql,
            "columnas": columnas,
            "filas": filas,
            "total_filas": len(filas),
        }
