"""Utilidades compartidas de validación para integración de conciliación."""

from __future__ import annotations

import logging
import time
from datetime import date
from typing import Any

from rest_framework import status
from rest_framework.request import Request

from ewoa.conciliacion.errors.errores_conciliacion import (
    ConciliacionEmpresaNoAutorizadaError,
    ConciliacionError,
    ConciliacionParametroRequeridoError,
    ConciliacionSinModuloContabilidadError,
)
from ewoa.core.utils.plan_modulo import empresa_tiene_modulo_contabilidad

logger = logging.getLogger(__name__)


def obtener_empresa_id_usuario(user) -> int | None:
    """Resuelve el id de empresa del usuario autenticado."""
    empresa = getattr(user, "empresa", None)
    return getattr(empresa, "id", None) or getattr(user, "empresa_id", None)


def validar_rango_fechas_conciliacion(
    fecha_inicial_str: str | None,
    fecha_final_str: str | None,
) -> tuple[date, date]:
    """Parsea y valida fechaInicial/fechaFinal (YYYY-MM-DD)."""
    if not fecha_inicial_str:
        raise ConciliacionParametroRequeridoError(
            "El parámetro 'fechaInicial' es requerido (formato YYYY-MM-DD)."
        )
    if not fecha_final_str:
        raise ConciliacionParametroRequeridoError(
            "El parámetro 'fechaFinal' es requerido (formato YYYY-MM-DD)."
        )
    try:
        fecha_inicial = date.fromisoformat(fecha_inicial_str)
    except ValueError:
        raise ConciliacionParametroRequeridoError(
            f"'fechaInicial' tiene formato inválido: '{fecha_inicial_str}'. Use YYYY-MM-DD."
        )
    try:
        fecha_final = date.fromisoformat(fecha_final_str)
    except ValueError:
        raise ConciliacionParametroRequeridoError(
            f"'fechaFinal' tiene formato inválido: '{fecha_final_str}'. Use YYYY-MM-DD."
        )
    if fecha_inicial > fecha_final:
        raise ConciliacionParametroRequeridoError(
            "'fechaInicial' no puede ser mayor que 'fechaFinal'."
        )
    return fecha_inicial, fecha_final


def validar_empresa_id_request(
    request: Request,
    empresa_id_usuario: int | None,
    *,
    requerido: bool = True,
) -> None:
    """
    Valida parámetro ``empresaId`` según spec de integración.

    Si ``requerido`` es True (típico en GET), debe venir en query y coincidir
    con la empresa del JWT/sesión.
    Si ``requerido`` es False (típico en POST), si viene en query debe coincidir.
    """
    raw = request.query_params.get("empresaId")
    if raw in (None, ""):
        if requerido:
            raise ConciliacionParametroRequeridoError(
                "El parámetro 'empresaId' es requerido."
            )
        return
    try:
        empresa_id_param = int(str(raw).strip())
    except (TypeError, ValueError):
        raise ConciliacionParametroRequeridoError(f"'empresaId' inválido: '{raw}'.")
    if empresa_id_usuario is None or empresa_id_param != int(empresa_id_usuario):
        raise ConciliacionEmpresaNoAutorizadaError()


def resolver_empresa_conciliacion(
    request: Request,
    *,
    requerir_empresa_id_param: bool = True,
    verificar_modulo_fn: Any = None,
) -> int:
    """
    Resuelve y valida la empresa para el endpoint de conciliación.

    Valida:
    1. Usuario con empresa asociada (400).
    2. Empresa con módulo de Contabilidad activo (403).
    3. Parámetro ``empresaId`` coincide con la empresa del token/sesión (400/403).
    """
    user = request.user
    empresa_id = obtener_empresa_id_usuario(user)
    if not empresa_id:
        raise ConciliacionError(
            "El usuario no tiene una empresa asociada.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    check_fn = verificar_modulo_fn or empresa_tiene_modulo_contabilidad
    if not check_fn(empresa_id):
        raise ConciliacionSinModuloContabilidadError(
            "La empresa no tiene el módulo de Contabilidad habilitado."
        )
    validar_empresa_id_request(
        request,
        empresa_id,
        requerido=requerir_empresa_id_param,
    )
    return int(empresa_id)


def registrar_auditoria_conciliacion(
    *,
    request: Request,
    endpoint: str,
    empresa_id: int | None,
    usuario_id: int | None,
    status_code: int,
    inicio: float,
    extra: dict[str, Any] | None = None,
) -> None:
    """Auditoría mínima exigida por la spec (log estructurado)."""
    elapsed_ms = int((time.monotonic() - inicio) * 1000)
    payload = {
        "endpoint": endpoint,
        "empresa_id": empresa_id,
        "usuario_id": usuario_id,
        "ip": request.META.get("REMOTE_ADDR"),
        "status_code": status_code,
        "elapsed_ms": elapsed_ms,
    }
    if extra:
        payload.update(extra)
    logger.info("Conciliación auditoría %s", payload)
