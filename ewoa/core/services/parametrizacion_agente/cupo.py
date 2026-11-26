"""Tope de llamadas a Nefer. No se mezcla con el cupo de OceanicIA."""

from __future__ import annotations

import logging

from django.conf import settings

from ewoa.core.services.admin_api_client import (
    get_empresa_parametrizacion_agente_limite,
)

logger = logging.getLogger(__name__)

LIMITE_POR_DEFECTO = 50


def limite_interacciones(empresa_id: int | None) -> int:
    default = _default()
    if not empresa_id:
        return default
    data = get_empresa_parametrizacion_agente_limite(int(empresa_id))
    if not isinstance(data, dict):
        return default
    raw = data.get("parametrizacion_agente_limite_interacciones")
    try:
        valor = int(raw)
    except (TypeError, ValueError):
        logger.warning(
            "Límite de parametrización agente inválido para empresa %s",
            empresa_id,
        )
        return default
    if valor < 1:
        return default
    return valor


def _default() -> int:
    raw = getattr(
        settings, "PARAMETRIZACION_AGENTE_LIMITE_DEFAULT", LIMITE_POR_DEFECTO
    )
    try:
        valor = int(raw)
    except (TypeError, ValueError):
        return LIMITE_POR_DEFECTO
    return valor if valor >= 1 else LIMITE_POR_DEFECTO
