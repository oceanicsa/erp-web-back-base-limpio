"""Resolución de tenant para endpoints públicos de marketing (sin sesión)."""

from __future__ import annotations

import json
import logging
from typing import Optional

from django.http import HttpRequest

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.pos_qr.services.tenant_context import get_empresa_from_admin
from ewoa.woocommerce.services.tenant_context import resolve_empresa_by_nit

logger = logging.getLogger(__name__)


def resolve_empresa_for_public_marketing(
    empresa_param: str,
) -> Optional[SuscriptorEmpresa]:
    """Resuelve SuscriptorEmpresa por id numérico o NIT."""
    param = (empresa_param or "").strip()
    if not param:
        return None
    if param.isdigit():
        return get_empresa_from_admin(int(param))
    return resolve_empresa_by_nit(param)


def empresa_param_from_request(request: HttpRequest) -> str:
    """Lee ``empresa`` desde query, form o JSON (enlace del correo usa query)."""
    param = (request.GET.get("empresa") or "").strip()
    if param:
        return param

    if request.method not in ("POST", "PUT", "PATCH"):
        return ""

    param = (request.POST.get("empresa") or "").strip()
    if param:
        return param

    content_type = (request.content_type or "").split(";")[0].strip().lower()
    if content_type != "application/json":
        return ""

    body = getattr(request, "body", b"") or b""
    if not body:
        return ""

    try:
        payload = json.loads(body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
        logger.debug("public/baja: cuerpo JSON inválido al leer empresa")
        return ""

    if not isinstance(payload, dict):
        return ""

    return str(payload.get("empresa") or "").strip()
