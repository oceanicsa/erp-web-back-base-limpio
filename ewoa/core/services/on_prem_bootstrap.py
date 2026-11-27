"""Catálogo mínimo Suscriptor + SuscriptorEmpresa en la misma BD (on-prem)."""

import os
from typing import Optional, Tuple

from django.conf import settings
from django.db import transaction
from django.db.models import Q

from ewoa.core.models.configuracion_general import (
    ConfiguracionGeneral,
    ConfiguracionGeneralOpciones,
)
from ewoa.core.models.suscriptor import Suscriptor, SuscriptorEmpresa


def is_single_tenant_mode() -> bool:
    return bool(getattr(settings, "ERP_SINGLE_TENANT", False))


def default_database_meta() -> dict:
    cfg = settings.DATABASES.get("default") or {}
    host = (cfg.get("HOST") or os.environ.get("POSTGRES_HOST") or "postgres").strip()
    port = str(cfg.get("PORT") or os.environ.get("POSTGRES_PORT") or "5432")
    name = (cfg.get("NAME") or os.environ.get("POSTGRES_DB") or "ewoa").strip()
    return {"bd_host": host, "bd_port": port, "bd_schema": name}


def _ensure_db_config_general(meta: dict) -> None:
    ConfiguracionGeneral.objects.get_or_create(
        configuracion=ConfiguracionGeneralOpciones.DBHost.value,
        defaults={"valor_texto": meta["bd_host"]},
    )
    ConfiguracionGeneral.objects.get_or_create(
        configuracion=ConfiguracionGeneralOpciones.DBPort.value,
        defaults={"valor_texto": meta["bd_port"]},
    )


def _align_connection_fields(
    suscriptor: Suscriptor, empresa: SuscriptorEmpresa, meta: dict, subdominio: str
) -> None:
    Suscriptor.objects.filter(pk=suscriptor.pk).update(
        bd_host=meta["bd_host"],
        bd_port=meta["bd_port"],
        bd_schema=meta["bd_schema"],
        subdominio=subdominio,
    )
    SuscriptorEmpresa.objects.filter(pk=empresa.pk).update(
        bd_host=meta["bd_host"],
        bd_port=meta["bd_port"],
        bd_schema=meta["bd_schema"],
    )


@transaction.atomic
def bootstrap_on_prem_catalog(
    *,
    nit: str,
    razon_social: str,
    suscriptor_identificacion: str,
    suscriptor_nombre: str,
    suscriptor_email: str,
    empresa_email: str,
    subdominio: str = "onprem",
    force: bool = False,
) -> Tuple[Suscriptor, SuscriptorEmpresa]:
    """Crea o alinea un único SuscriptorEmpresa apuntando a DATABASE default."""
    if not is_single_tenant_mode():
        raise ValueError("ERP_SINGLE_TENANT debe estar activo para bootstrap on-prem.")

    meta = default_database_meta()
    _ensure_db_config_general(meta)

    empresa = (
        SuscriptorEmpresa.objects.order_by("id")
        .filter(es_empresa_principal=True)
        .first()
        or SuscriptorEmpresa.objects.order_by("id").first()
    )
    if empresa and not force:
        suscriptor = empresa.suscriptor
        _align_connection_fields(suscriptor, empresa, meta, subdominio)
        return suscriptor, empresa

    if empresa and force:
        suscriptor = empresa.suscriptor
        empresa.razon_social = razon_social
        empresa.nit = nit.upper()
        empresa.email = empresa_email
        empresa.es_empresa_principal = True
        empresa.activo = True
        empresa.save()
        _align_connection_fields(suscriptor, empresa, meta, subdominio)
        return suscriptor, empresa

    suscriptor = Suscriptor.objects.filter(
        identificacion=suscriptor_identificacion.upper()
    ).first()
    if not suscriptor:
        suscriptor = Suscriptor(
            identificacion=suscriptor_identificacion.upper(),
            nombre=suscriptor_nombre,
            email=suscriptor_email,
        )
        suscriptor.save()

    empresa = SuscriptorEmpresa(
        suscriptor=suscriptor,
        nit=nit.upper(),
        razon_social=razon_social,
        email=empresa_email,
        es_empresa_principal=True,
        activo=True,
    )
    empresa.save()
    _align_connection_fields(suscriptor, empresa, meta, subdominio)
    empresa.refresh_from_db()
    suscriptor.refresh_from_db()
    return suscriptor, empresa


def link_users_to_empresa(empresa_id: int, email: Optional[str] = None) -> int:
    from ewoa.users.models import User

    qs = User.all_objects.filter(is_deleted=False)
    if email:
        qs = qs.filter(email__iexact=email.strip())
    else:
        qs = qs.filter(Q(empresa_id__isnull=True) | Q(empresa_id=0))
    return qs.update(empresa_id=empresa_id)