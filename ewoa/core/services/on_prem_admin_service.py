"""Administrador local on-prem (superuser + grupo Administrador)."""

from __future__ import annotations

import os
from typing import Optional

from django.contrib.auth import get_user_model
from django.db import transaction

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.on_prem_bootstrap import is_single_tenant_mode
from django.contrib.auth.models import Group

from ewoa.users.services.user_role_service import (
    ROLE_GROUP_NAMES,
    UserRoleType,
    ensure_default_role_groups,
)

User = get_user_model()


def _empresa_principal_id() -> Optional[int]:
    row = (
        SuscriptorEmpresa.objects.filter(es_empresa_principal=True, activo=True)
        .order_by("id")
        .values_list("id", flat=True)
        .first()
    )
    if row:
        return int(row)
    return (
        SuscriptorEmpresa.objects.order_by("id")
        .values_list("id", flat=True)
        .first()
    )


@transaction.atomic
def ensure_on_prem_administrator(
    *,
    email: str,
    password: str,
    username: Optional[str] = None,
    nombre: str = "Administrador",
    empresa_id: Optional[int] = None,
) -> User:
    if not is_single_tenant_mode():
        raise ValueError("Solo aplica con ERP_SINGLE_TENANT=true.")

    email_norm = email.strip().lower()
    if not email_norm or not password:
        raise ValueError("email y password son obligatorios.")

    eid = empresa_id or _empresa_principal_id()
    if not eid:
        raise ValueError(
            "No hay SuscriptorEmpresa. Ejecute bootstrap_on_prem primero."
        )

    ensure_default_role_groups()

    uname = (username or email_norm.split("@")[0]).strip()[:150]
    user = User.all_objects.filter(email__iexact=email_norm).first()
    if user is None:
        user = User(username=uname, email=email_norm, nombre=nombre)
    else:
        user.username = uname
        user.nombre = nombre or user.nombre

    user.is_active = True
    user.is_staff = True
    user.is_superuser = True
    user.is_deleted = False
    user.empresa_id = eid
    user.set_password(password)
    user.save(using="default")

    admin_group = Group.objects.get(
        name=ROLE_GROUP_NAMES[UserRoleType.ADMINISTRADOR]
    )
    user.groups.set([admin_group])

    from ewoa.users.utils import sync_user_to_company_db

    try:
        sync_user_to_company_db(user)
    except Exception:
        pass

    return user


def admin_credentials_from_env() -> tuple[str, str]:
    email = (os.environ.get("ON_PREM_ADMIN_EMAIL") or "").strip()
    password = (os.environ.get("ON_PREM_ADMIN_PASSWORD") or "").strip()
    return email, password