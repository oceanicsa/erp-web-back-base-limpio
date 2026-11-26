"""PrintBridge: JWT, plan, enroll y registro de agente."""

from __future__ import annotations
from django.utils.translation import gettext as _

import hashlib
import hmac
import secrets
import string
from datetime import timedelta
from typing import Any

import jwt
from django.conf import settings
from django.contrib.auth import authenticate
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.services.plan_validator import PlanValidator
from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.inventory.models.bodega import Bodega
from ewoa.pos.models.print_bridge import (
    PrintBridgeAgente,
    PrintBridgeEnrollCode,
)
from ewoa.pos.services.print_bridge_tenant_resolver import (
    invalidate_print_bridge_enroll_code_index_for_empresa,
    mark_print_bridge_enroll_code_index_used,
    sync_print_bridge_enroll_code_index,
    sync_print_bridge_tenant_key_index,
)

def _active_tenant_db_alias() -> str:
    """BD tenant enlazada por middleware o usuario (select_for_update exige atomic en ese alias)."""
    from ewoa.core.middleware import get_current_db_name, get_current_empresa
    from ewoa.core.routers import ensure_company_database

    alias = get_current_db_name()
    empresa = get_current_empresa()
    if empresa and alias and alias != "default":
        ensure_company_database(empresa)
        return alias
    return resolve_tenant_db_alias()


FEATURE_IMPRESION_DIRECTA = "impresion_directa"

ACCESS_TOKEN_TTL = timedelta(hours=1)
ENROLL_CODE_TTL = timedelta(minutes=10)

IMPRESION_DIRECTA_INACTIVA_MSG = (
    "Impresión directa no está activa o la suscripción venció. "
    "Renueve el add-on para continuar imprimiendo."
)

JWT_ALGORITHM = "HS256"
SCOPE_PRINT_BRIDGE = "print_bridge"


def _jwt_secret() -> str:
    secret = (getattr(settings, "PRINT_BRIDGE_JWT_SECRET", None) or "").strip()
    if not secret:
        secret = (getattr(settings, "SECRET_KEY", "") or "").strip()
    if not secret:
        raise RuntimeError("Configure PRINT_BRIDGE_JWT_SECRET o SECRET_KEY.")
    return secret


def tenant_bridge_key() -> str:
    """Clave de tenant (similar a PrintNode API key) para validación extra."""
    env_key = (getattr(settings, "PRINT_BRIDGE_TENANT_KEY", None) or "").strip()
    if env_key:
        return env_key
    return ConfiguracionGeneral.get_text("print_bridge_tenant_key", default="").strip()


def _sync_tenant_key_index(key: str) -> None:
    from ewoa.core.middleware import get_current_empresa

    empresa = get_current_empresa()
    if not empresa:
        return
    sync_print_bridge_tenant_key_index(empresa=empresa, tenant_key=key)


def ensure_tenant_bridge_key() -> str:
    """Una clave estable por empresa (BD tenant); se crea al generar el primer código."""
    existing = tenant_bridge_key()
    if existing:
        _sync_tenant_key_index(existing)
        return existing
    new_key = secrets.token_urlsafe(18)[:32]
    ConfiguracionGeneral.objects.update_or_create(
        configuracion="print_bridge_tenant_key",
        defaults={"valor_texto": new_key},
    )
    _sync_tenant_key_index(new_key)
    return new_key


def empresa_tiene_impresion_directa(request) -> bool:
    """Add-on activo en admin (SuscriptorEmpresa) vía PlanValidator."""
    if not request.user or not request.user.is_authenticated:
        return False
    try:
        validator = PlanValidator(request)
    except ValidationError:
        return False
    return validator.has_feature(FEATURE_IMPRESION_DIRECTA)


def require_impresion_directa_for_user(user, request) -> None:
    """Valida feature usando el usuario indicado (p. ej. tras authenticate)."""
    if not user or not user.is_authenticated:
        raise ValidationError({"message": "Usuario no autenticado."})
    class _Req:
        pass

    fake = _Req()
    fake.user = user
    fake.session = getattr(request, "session", {})
    if not empresa_tiene_impresion_directa(fake):
        raise ValidationError(
            {
                "message": "Impresión directa no está activa en su plan.",
                "errors": [
                    {
                        "code": "PLAN_FEATURE_IMPRESION_DIRECTA",
                        "message": "Contrate el add-on de impresión directa para usar PrintBridge.",
                        "field": None,
                    }
                ],
                "is_plan_error": True,
            }
        )


def require_impresion_directa(request) -> None:
    require_impresion_directa_for_user(request.user, request)


def _empresa_id_en_contexto_tenant() -> int | None:
    from ewoa.core.middleware import get_current_empresa

    empresa = get_current_empresa()
    if not empresa:
        return None
    return int(empresa.id)


def require_impresion_directa_admin_en_tenant() -> None:
    """Add-on vigente en admin (gratis o suscripción pagada)."""
    from ewoa.core.services.impresion_directa_admin_service import (
        empresa_tiene_impresion_directa_admin,
    )

    if not empresa_tiene_impresion_directa_admin(_empresa_id_en_contexto_tenant()):
        raise ValidationError(
            {
                "message": IMPRESION_DIRECTA_INACTIVA_MSG,
                "errors": [
                    {
                        "code": "PLAN_FEATURE_IMPRESION_DIRECTA",
                        "message": IMPRESION_DIRECTA_INACTIVA_MSG,
                        "field": None,
                    }
                ],
                "is_plan_error": True,
            }
        )


def _hash_refresh(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _generate_enroll_code() -> str:
    alphabet = string.ascii_uppercase + string.digits
    for _ in range(20):
        code = "".join(secrets.choice(alphabet) for _ in range(6))
        if not PrintBridgeEnrollCode.objects.filter(code=code).exists():
            return code
    raise RuntimeError(_("No se pudo generar código de emparejamiento."))


def create_enroll_code(request) -> dict[str, Any]:
    require_impresion_directa(request)
    user = request.user
    ensure_tenant_bridge_key()
    now = timezone.now()
    empresa_id = getattr(user, "empresa_id", None)
    if empresa_id:
        invalidate_print_bridge_enroll_code_index_for_empresa(int(empresa_id))
    # Un solo código vigente por empresa (tenant): invalida los anteriores sin usar.
    PrintBridgeEnrollCode.objects.filter(
        used_at__isnull=True,
        expires_at__gt=now,
    ).update(used_at=now)
    code = _generate_enroll_code()
    row = PrintBridgeEnrollCode.objects.create(
        code=code,
        bodega=None,
        created_by=user,
        expires_at=now + ENROLL_CODE_TTL,
    )
    if empresa_id:
        sync_print_bridge_enroll_code_index(
            empresa_id=int(empresa_id),
            code=row.code,
            expires_at=row.expires_at,
        )
    return {
        "code": row.code,
        "expires_at": row.expires_at.isoformat(),
    }


def _issue_tokens(agente: PrintBridgeAgente) -> dict[str, Any]:
    require_impresion_directa_admin_en_tenant()
    refresh = secrets.token_urlsafe(48)
    agente.refresh_token_hash = _hash_refresh(refresh)
    agente.save(update_fields=["refresh_token_hash", "updated_at"])

    now = timezone.now()
    access_payload = {
        "sub": str(agente.agent_uuid),
        "typ": "print_bridge_access",
        "scope": SCOPE_PRINT_BRIDGE,
        "bodega_id": agente.bodega_id,
        "tenant_key": tenant_bridge_key() or None,
        "iat": int(now.timestamp()),
        "exp": int((now + ACCESS_TOKEN_TTL).timestamp()),
    }
    access = jwt.encode(access_payload, _jwt_secret(), algorithm=JWT_ALGORITHM)
    return {
        "agent_uuid": str(agente.agent_uuid),
        "access_token": access,
        "refresh_token": refresh,
        "tenant_key": tenant_bridge_key() or None,
        "access_expires_in": int(ACCESS_TOKEN_TTL.total_seconds()),
    }


def decode_agent_access_token(token: str) -> dict[str, Any]:
    payload = jwt.decode(
        token,
        _jwt_secret(),
        algorithms=[JWT_ALGORITHM],
        options={"require": ["exp", "sub", "typ"]},
    )
    if payload.get("typ") != "print_bridge_access":
        raise jwt.InvalidTokenError("Tipo de token inválido.")
    if payload.get("scope") != SCOPE_PRINT_BRIDGE:
        raise jwt.InvalidTokenError("Scope inválido.")
    tk = (payload.get("tenant_key") or "").strip()
    if tk:
        from ewoa.pos.services.print_bridge_tenant_resolver import (
            PrintBridgeTenantKeyError,
            bind_tenant_by_tenant_key,
        )

        try:
            bind_tenant_by_tenant_key(tk)
        except PrintBridgeTenantKeyError as exc:
            raise jwt.InvalidTokenError(str(exc)) from exc
    expected = tenant_bridge_key()
    if expected and tk != expected:
        raise jwt.InvalidTokenError("Tenant key inválida.")
    return payload


def register_agent_with_enroll_code(
    *,
    code: str,
    tenant_key: str,
    machine_fingerprint: str,
    nombre_equipo: str,
    version_agente: str,
) -> dict[str, Any]:
    expected = tenant_bridge_key()
    normalized = (code or "").strip().upper()
    db_alias = _active_tenant_db_alias()
    with transaction.atomic(using=db_alias):
        enroll = (
            PrintBridgeEnrollCode.objects.select_for_update(of=("self",))
            .filter(code=normalized)
            .first()
        )
        if not enroll or not enroll.is_valid:
            raise ValidationError({"message": "Código inválido, expirado o ya usado."})

        # El código wizard ya autentica el emparejamiento; la clave tenant es opcional.
        if expected and (tenant_key or "").strip() and (tenant_key or "").strip() != expected:
            raise ValidationError({"message": "Clave de empresa incorrecta."})

        enroll.used_at = timezone.now()
        enroll.save(update_fields=["used_at"])
        mark_print_bridge_enroll_code_index_used(normalized)

        agente = PrintBridgeAgente.objects.create(
            bodega=None,
            nombre_equipo=(nombre_equipo or "")[:200],
            machine_fingerprint=(machine_fingerprint or "")[:128],
            registered_by=enroll.created_by,
            version_agente=(version_agente or "")[:40],
        )
    return _issue_tokens(agente)


def register_agent_with_erp_credentials(
    request,
    *,
    username: str,
    password: str,
    bodega_id: int | None,
    machine_fingerprint: str,
    nombre_equipo: str,
    version_agente: str,
) -> dict[str, Any]:
    user = authenticate(
        request,
        username=(username or "").strip(),
        password=password or "",
    )
    if not user or not user.is_active:
        raise ValidationError({"message": "Usuario o contraseña incorrectos."})
    require_impresion_directa_for_user(user, request)
    if not user.has_perm("inventory.change_bodega") and not user.is_staff:
        raise ValidationError(
            {
                "message": "El usuario debe ser administrador de configuración (permiso bodegas)."
            }
        )
    bodega = None
    if bodega_id is not None:
        bodega = Bodega.objects.filter(pk=int(bodega_id), activo=True).first()
        if not bodega:
            raise ValidationError({"message": "Bodega no válida."})

    agente = PrintBridgeAgente.objects.create(
        bodega=bodega,
        nombre_equipo=(nombre_equipo or "")[:200],
        machine_fingerprint=(machine_fingerprint or "")[:128],
        registered_by=user,
        version_agente=(version_agente or "")[:40],
    )
    return _issue_tokens(agente)


def refresh_agent_tokens(refresh_token: str, agent_uuid: str) -> dict[str, Any]:
    require_impresion_directa_admin_en_tenant()
    agente = PrintBridgeAgente.objects.filter(
        agent_uuid=agent_uuid,
        estado=PrintBridgeAgente.ESTADO_ACTIVO,
    ).first()
    if not agente or not agente.refresh_token_hash:
        raise ValidationError({"message": "Agente no encontrado o revocado."})
    expected = agente.refresh_token_hash
    actual = _hash_refresh(refresh_token or "")
    if not hmac.compare_digest(expected, actual):
        raise ValidationError({"message": "Refresh token inválido."})
    return _issue_tokens(agente)


def get_agent_from_access_token(token: str) -> PrintBridgeAgente:
    require_impresion_directa_admin_en_tenant()
    payload = decode_agent_access_token(token)
    agente = PrintBridgeAgente.objects.filter(
        agent_uuid=payload["sub"],
        estado=PrintBridgeAgente.ESTADO_ACTIVO,
    ).select_related("bodega").first()
    if not agente:
        raise ValidationError({"message": "Agente no encontrado."})
    return agente
