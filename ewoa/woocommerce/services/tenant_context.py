"""Enlace de tenant para webhooks WooCommerce (petición sin usuario autenticado)."""

from __future__ import annotations

import logging
from typing import Optional

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.pos_qr.services.tenant_context import bind_tenant_context_for_empresa

logger = logging.getLogger("ewoa.woocommerce.order_webhook")


def resolve_empresa_by_nit(nit: str) -> Optional[SuscriptorEmpresa]:
    nit_clean = (nit or "").strip()
    if not nit_clean:
        return None
    return (
        SuscriptorEmpresa.objects.using("default")
        .filter(nit__iexact=nit_clean, activo=True)
        .first()
    )


def bind_tenant_context_for_empresa_nit(nit: str) -> SuscriptorEmpresa:
    empresa = resolve_empresa_by_nit(nit)
    if not empresa:
        raise ValueError(f"No hay empresa activa con NIT {nit!r}")
    db_alias = bind_tenant_context_for_empresa(empresa)
    logger.info(
        "[WC_ORDER] Tenant enlazado nit=%r empresa_id=%s db_alias=%s",
        nit,
        empresa.id,
        db_alias,
    )
    return empresa
