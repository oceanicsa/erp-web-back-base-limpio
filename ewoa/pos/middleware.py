"""
Enlaza BD tenant en API PrintBridge del agente (sin sesión ERP).
"""

from __future__ import annotations

import json
import logging
import re

import jwt
from django.http import JsonResponse
from django.utils.deprecation import MiddlewareMixin

from ewoa.pos.services.print_bridge_agent_logging import (
    agent_uuid_from_body,
    log_print_bridge_agent_denied,
)
from ewoa.pos.services.print_bridge_auth import JWT_ALGORITHM, _jwt_secret
from ewoa.pos.services.print_bridge_tenant_resolver import (
    PrintBridgeTenantKeyError,
    bind_tenant_by_enroll_code,
    bind_tenant_by_tenant_key,
)

logger = logging.getLogger(__name__)

PRINT_BRIDGE_REGISTER = re.compile(
    r"^/api/pos/print-bridge/agents/register/?$",
)

PRINT_BRIDGE_JOB_ACK = re.compile(
    r"^/api/pos/print-bridge/jobs/\d+/ack/?$",
)
PRINT_BRIDGE_AGENT_PREFIXES = (
    "/api/pos/print-bridge/agents/",
    "/api/pos/print-bridge/jobs/pending/",
)


def _is_print_bridge_agent_route(path: str) -> bool:
    path = (path or "").rstrip("/") + "/"
    if PRINT_BRIDGE_JOB_ACK.match(path.rstrip("/")):
        return True
    return any(
        path.startswith(p.rstrip("/") + "/") for p in PRINT_BRIDGE_AGENT_PREFIXES
    )


def _tenant_key_from_bearer(request) -> str | None:
    auth = request.headers.get("Authorization") or ""
    if not auth.startswith("Bearer "):
        return None
    token = auth[7:].strip()
    if not token:
        return None
    try:
        payload = jwt.decode(
            token,
            _jwt_secret(),
            algorithms=[JWT_ALGORITHM],
            options={"verify_exp": False},
        )
    except jwt.InvalidTokenError:
        return None
    key = (payload.get("tenant_key") or "").strip()
    return key or None


def _json_body(request) -> dict | None:
    if request.method not in ("POST", "PUT", "PATCH"):
        return None
    try:
        raw = getattr(request, "body", b"") or b""
        if not raw:
            return None
        data = json.loads(raw.decode("utf-8"))
        return data if isinstance(data, dict) else None
    except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
        return None


def _tenant_key_from_body(request) -> str | None:
    data = _json_body(request)
    if not data:
        return None
    key = (data.get("tenant_key") or "").strip()
    return key or None


def _enroll_code_from_body(request) -> str | None:
    data = _json_body(request)
    if not data:
        return None
    code = (data.get("enroll_code") or "").strip().upper()
    return code or None


def extract_print_bridge_tenant_key(request) -> str | None:
    return _tenant_key_from_bearer(request) or _tenant_key_from_body(request)


class PrintBridgeAgentTenantMiddleware(MiddlewareMixin):
    """
    Debe ir después de AuthenticationMiddleware y antes de DynamicDatabaseMiddleware.
    """

    def process_request(self, request):
        path = request.path or ""
        if not _is_print_bridge_agent_route(path):
            return None

        user = getattr(request, "user", None)
        if user and getattr(user, "is_authenticated", False):
            return None

        path_norm = path.rstrip("/") + "/"
        is_register = bool(PRINT_BRIDGE_REGISTER.match(path_norm))
        enroll_code = _enroll_code_from_body(request) if is_register else None
        tenant_key = extract_print_bridge_tenant_key(request)
        empresa = None
        # Wizard: el código define el tenant; tenant_key del instalador puede estar
        # desactualizado y no debe pisar el enroll_code en /register/.
        if is_register and enroll_code:
            try:
                empresa = bind_tenant_by_enroll_code(enroll_code)
            except PrintBridgeTenantKeyError as exc:
                return JsonResponse(
                    {
                        "message": str(exc),
                        "errors": [{"code": "PB_TENANT_003", "field": "enroll_code"}],
                    },
                    status=400,
                )
        elif tenant_key:
            try:
                empresa = bind_tenant_by_tenant_key(tenant_key)
            except PrintBridgeTenantKeyError as exc:
                log_print_bridge_agent_denied(
                    request,
                    status_code=400,
                    motivo=f"tenant_key inválido: {exc}",
                    agent_uuid=agent_uuid_from_body(_json_body(request)),
                )
                return JsonResponse(
                    {
                        "message": str(exc),
                        "errors": [{"code": "PB_TENANT_002", "field": "tenant_key"}],
                    },
                    status=400,
                )

        if not empresa:
            log_print_bridge_agent_denied(
                request,
                status_code=400,
                motivo="falta tenant_key o enroll_code",
                agent_uuid=agent_uuid_from_body(_json_body(request)),
            )
            return JsonResponse(
                {
                    "message": (
                        "Falta tenant_key (instalador del ERP) o, en registro, "
                        "un enroll_code válido."
                    ),
                    "errors": [{"code": "PB_TENANT_001", "field": "tenant_key"}],
                },
                status=400,
            )

        request.print_bridge_empresa_id = empresa.id
        return None
