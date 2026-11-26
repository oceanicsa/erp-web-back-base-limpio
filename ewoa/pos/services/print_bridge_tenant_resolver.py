"""Resolución de tenant PrintBridge (agente sin sesión ERP)."""

from __future__ import annotations
from django.utils.translation import gettext as _

import logging
from typing import Optional

from django.db.utils import OperationalError, ProgrammingError
from django.utils import timezone

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.pos.models.print_bridge import PrintBridgeEnrollCode
from ewoa.pos.models.print_bridge_enroll_code_index import PrintBridgeEnrollCodeIndex
from ewoa.pos.models.print_bridge_tenant_key_index import PrintBridgeTenantKeyIndex
from ewoa.pos_qr.services.tenant_context import (
    bind_tenant_context_for_empresa,
    clear_qr_tenant_context,
)

logger = logging.getLogger(__name__)


class PrintBridgeTenantKeyError(ValueError):
    """tenant_key desconocido o empresa inactiva."""


def resolve_empresa_by_tenant_key(tenant_key: str) -> Optional[SuscriptorEmpresa]:
    key = (tenant_key or "").strip()
    if not key:
        return None
    try:
        index = (
            PrintBridgeTenantKeyIndex.objects.using("default")
            .select_related("empresa", "empresa__suscriptor")
            .filter(tenant_key=key)
            .first()
        )
    except ProgrammingError:
        logger.exception(
            "PrintBridge: falta tabla pos_print_bridge_tenant_key_index en default "
            "(migrate admin core.0081)."
        )
        return None
    if not index or not index.empresa.activo:
        return None
    return index.empresa


def bind_tenant_by_tenant_key(tenant_key: str) -> SuscriptorEmpresa:
    empresa = resolve_empresa_by_tenant_key(tenant_key)
    if not empresa:
        raise PrintBridgeTenantKeyError(
            "Clave de empresa (tenant_key) no válida o empresa inactiva."
        )
    bind_tenant_context_for_empresa(empresa)
    return empresa


def sync_print_bridge_tenant_key_index(
    *,
    empresa: SuscriptorEmpresa,
    tenant_key: str,
) -> None:
    key = (tenant_key or "").strip()
    if not key or not empresa or not empresa.pk:
        return
    PrintBridgeTenantKeyIndex.objects.using("default").update_or_create(
        empresa_id=empresa.id,
        defaults={"tenant_key": key},
    )
    logger.debug(
        "PrintBridge tenant_key index sync empresa_id=%s",
        empresa.id,
    )


def sync_print_bridge_enroll_code_index(
    *,
    empresa_id: int,
    code: str,
    expires_at,
) -> None:
    normalized = (code or "").strip().upper()
    if not normalized or not empresa_id:
        return
    try:
        PrintBridgeEnrollCodeIndex.objects.using("default").update_or_create(
            code=normalized,
            defaults={
                "empresa_id": int(empresa_id),
                "expires_at": expires_at,
                "used_at": None,
            },
        )
    except ProgrammingError:
        logger.exception(
            "PrintBridge: falta pos_print_bridge_enroll_code_index (migrate 0084)."
        )


def invalidate_print_bridge_enroll_code_index_for_empresa(empresa_id: int) -> None:
    if not empresa_id:
        return
    now = timezone.now()
    try:
        PrintBridgeEnrollCodeIndex.objects.using("default").filter(
            empresa_id=int(empresa_id),
            used_at__isnull=True,
        ).update(used_at=now)
    except ProgrammingError:
        pass


def mark_print_bridge_enroll_code_index_used(code: str) -> None:
    normalized = (code or "").strip().upper()
    if not normalized:
        return
    try:
        PrintBridgeEnrollCodeIndex.objects.using("default").filter(
            code=normalized
        ).update(used_at=timezone.now())
    except ProgrammingError:
        pass


def _bind_tenant_by_enroll_code_legacy_scan(normalized: str) -> SuscriptorEmpresa:
    """Fallback si el índice no existe o el código es anterior al deploy (TTL corto)."""
    qs = (
        SuscriptorEmpresa.objects.using("default")
        .filter(activo=True)
        .select_related("suscriptor")
    )
    for empresa in qs.iterator():
        bind_tenant_context_for_empresa(empresa)
        try:
            enroll = (
                PrintBridgeEnrollCode.objects.filter(code=normalized)
                .only("id", "used_at", "expires_at")
                .first()
            )
        except (ProgrammingError, OperationalError):
            logger.debug(
                "PrintBridge enroll scan: empresa_id=%s sin tablas o error BD.",
                empresa.id,
            )
            continue
        if enroll and enroll.is_valid:
            return empresa

    clear_qr_tenant_context()
    raise PrintBridgeTenantKeyError(
        "Código no encontrado, expirado o ya usado. Genere uno nuevo en el ERP."
    )


def bind_tenant_by_enroll_code(code: str) -> SuscriptorEmpresa:
    """
    Localiza la BD tenant con el código wizard (índice en default; sin barrido N).
    """
    normalized = (code or "").strip().upper()
    if len(normalized) < 6:
        raise PrintBridgeTenantKeyError(_("Código de emparejamiento inválido."))

    clear_qr_tenant_context()
    now = timezone.now()
    try:
        row = (
            PrintBridgeEnrollCodeIndex.objects.using("default")
            .select_related("empresa", "empresa__suscriptor")
            .filter(
                code=normalized,
                used_at__isnull=True,
                expires_at__gt=now,
            )
            .first()
        )
    except ProgrammingError:
        row = None

    if row and row.empresa.activo:
        bind_tenant_context_for_empresa(row.empresa)
        return row.empresa

    return _bind_tenant_by_enroll_code_legacy_scan(normalized)
