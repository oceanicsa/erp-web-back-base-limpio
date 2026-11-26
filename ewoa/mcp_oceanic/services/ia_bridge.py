"""Puente hacia servicios OceanicIA sin duplicar reglas de negocio."""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser

from ewoa.ia.errors import (
    IaAccionNoEjecutableError,
    IaAccionNoRegistradaError,
)
from ewoa.ia.services.action_service import IaActionResolution, IaActionService
from ewoa.ia.services.entidad_creacion_service import IaEntidadCreacionService
from ewoa.ia.services.readonly_query_service import (
    IaReadonlyQueryService,
    json_safe_value,
)
from ewoa.ia.services.sql_safety_service import IaSqlSafetyService

ACCIONES_CREACION = frozenset(
    {
        "crear_tercero",
        "crear_producto",
        "crear_factura_venta",
        "crear_factura_compra",
    }
)


def ejecutar_accion_catalogo(
    *,
    user: AbstractUser,
    action_name: str,
    params: dict[str, Any] | None,
    confirmado: bool,
) -> IaActionResolution:
    try:
        return IaActionService.resolve(
            user=user,
            action_name=action_name,
            params=dict(params or {}),
            erp_confirmed=confirmado,
        )
    except IaAccionNoRegistradaError as exc:
        raise IaAccionNoEjecutableError(
            motivo=str(getattr(exc, "detail", None) or exc)
        ) from exc


def ejecutar_creacion(
    *,
    user: AbstractUser,
    action_name: str,
    params: dict[str, Any],
    confirmado: bool,
) -> dict[str, Any]:
    if action_name not in ACCIONES_CREACION:
        raise IaAccionNoEjecutableError(
            motivo=f"acción no soportada en creación: {action_name}"
        )
    params = dict(params)
    params["confirmado"] = confirmado
    return IaEntidadCreacionService.ejecutar(
        user=user,
        action_name=action_name,
        params=params,
    )


def ejecutar_sql_seguro(
    *,
    user: AbstractUser,
    sql: str,
    limite_filas: int | None,
) -> dict[str, Any]:
    sql_limpio = (sql or "").strip()
    safe_sql = IaSqlSafetyService.validate(sql_limpio)
    if limite_filas and limite_filas > 0:
        safe_sql = f"{safe_sql.rstrip(';')} LIMIT {int(limite_filas)}"
    resultado = IaReadonlyQueryService.execute(user, safe_sql)
    return json_safe_value(resultado)
