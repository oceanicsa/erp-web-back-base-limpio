import logging
from dataclasses import dataclass
from typing import Iterable

from django.contrib.auth.models import Group, Permission

logger = logging.getLogger(__name__)
from django.db import transaction
from rest_framework import serializers


class UserRoleType:
    ADMINISTRADOR = "administrador"
    ESTANDAR = "estandar"
    PERSONALIZADO = "personalizado"

    CHOICES = (
        ADMINISTRADOR,
        ESTANDAR,
        PERSONALIZADO,
    )


ROLE_GROUP_NAMES = {
    UserRoleType.ADMINISTRADOR: "Administrador",
    UserRoleType.ESTANDAR: "Estandar",
}


def infer_user_role_type(user) -> str:
    """Infiere el tipo de rol expuesto al front según flags y grupos del usuario."""
    if getattr(user, "is_superuser", False) or getattr(user, "is_staff", False):
        return UserRoleType.ADMINISTRADOR
    admin_group = ROLE_GROUP_NAMES[UserRoleType.ADMINISTRADOR]
    if user.groups.filter(name__iexact=admin_group).exists():
        return UserRoleType.ADMINISTRADOR
    standard_group = ROLE_GROUP_NAMES[UserRoleType.ESTANDAR]
    if user.groups.filter(name__iexact=standard_group).exists():
        return UserRoleType.ESTANDAR
    return UserRoleType.PERSONALIZADO


EXCLUDED_STANDARD_PERMISSION_MODELS = {
    # Plan y suscripción
    ("core", "suscriptor"),
    ("core", "suscriptorempresa"),
    ("core", "suscriptorcontacto"),
    ("core", "suscriptorrestriccion"),
    # Habilitaciones DIAN / certificados
    ("core", "empresacertificadodigital"),
    # Resoluciones
    ("inventory", "resolucion"),
}

# Usuarios (gestión de usuarios, favoritos, logs, etc.)
EXCLUDED_STANDARD_PERMISSION_APP_LABELS = {"users"}

# Excepción puntual: no permitir modificar tipos de documento
EXCLUDED_STANDARD_PERMISSION_CODENAMES = {
    "change_tipodocumento",
    "view_producto_precios",
    "delete_documento",
    "add_configuraciongeneral",
    "change_configuraciongeneral",
    "delete_configuraciongeneral",
    "view_dashboard_balance_negocio",
    "change_nominaempresaconfig",
}

DEFAULT_AUTH_DB = "default"


@dataclass(frozen=True)
class RoleConfigResult:
    role_type: str
    groups: list[Group]
    user_permissions: list[Permission]
    is_staff: bool
    is_superuser: bool


def _ensure_group_permissions(
    group: Group, permissions: Iterable[Permission], *, db_alias: str
) -> None:
    """Asigna permisos al grupo en la BD indicada (evita mezclar PKs entre default/tenant)."""
    group = Group.objects.using(db_alias).get(name=group.name)
    perm_ids = [perm.pk for perm in permissions]

    through = group.permissions.through
    through.objects.using(db_alias).filter(group_id=group.pk).delete()
    if not perm_ids:
        return
    through.objects.using(db_alias).bulk_create(
        [
            through(group_id=group.pk, permission_id=permission_id)
            for permission_id in perm_ids
        ],
        ignore_conflicts=True,
    )


def _get_or_create_role_group(role_type: str, *, db_alias: str) -> Group:
    group_name = ROLE_GROUP_NAMES[role_type]
    Group.objects.using(db_alias).get_or_create(name=group_name)
    return Group.objects.using(db_alias).get(name=group_name)


def _build_standard_permissions(
    all_permissions: Iterable[Permission],
) -> list[Permission]:
    """Permisos del rol estándar: todos menos los excluidos por negocio."""
    permisos_estandar: list[Permission] = []
    for perm in all_permissions:
        app_label = perm.content_type.app_label
        model = perm.content_type.model

        if app_label in EXCLUDED_STANDARD_PERMISSION_APP_LABELS:
            continue
        if (app_label, model) in EXCLUDED_STANDARD_PERMISSION_MODELS:
            continue
        if perm.codename in EXCLUDED_STANDARD_PERMISSION_CODENAMES:
            continue

        permisos_estandar.append(perm)
    return permisos_estandar


def sync_role_groups(db_alias: str = DEFAULT_AUTH_DB) -> None:
    """Crea/actualiza grupos Administrador y Estandar en la BD indicada."""
    with transaction.atomic(using=db_alias):
        admin_group = _get_or_create_role_group(
            UserRoleType.ADMINISTRADOR, db_alias=db_alias
        )
        standard_group = _get_or_create_role_group(
            UserRoleType.ESTANDAR, db_alias=db_alias
        )

        all_permissions = (
            Permission.objects.using(db_alias).select_related("content_type").all()
        )
        _ensure_group_permissions(admin_group, all_permissions, db_alias=db_alias)
        _ensure_group_permissions(
            standard_group,
            _build_standard_permissions(all_permissions),
            db_alias=db_alias,
        )


@transaction.atomic
def ensure_default_role_groups() -> None:
    """Garantiza grupos estándar en la BD principal (login / usuarios)."""
    sync_role_groups(DEFAULT_AUTH_DB)


def ensure_company_role_groups(db_alias: str) -> None:
    """Sincroniza grupos Administrador/Estandar en la BD tenant de una empresa."""
    if not db_alias or db_alias == DEFAULT_AUTH_DB:
        return
    sync_role_groups(db_alias)


def _normalize_role_type(role_type: str | None) -> str | None:
    if not role_type:
        return None
    normalized = str(role_type).strip().lower()
    if normalized == "standard":
        return UserRoleType.ESTANDAR
    if normalized == "admin":
        return UserRoleType.ADMINISTRADOR
    if normalized == "custom":
        return UserRoleType.PERSONALIZADO
    return normalized


def resolve_role_configuration(
    *,
    role_type: str | None,
    groups: list[Group],
    user_permissions: list[Permission],
) -> RoleConfigResult:
    """
    Aplica reglas de negocio de roles para creación/edición.
    - Si se define role_type, tiene prioridad.
    - Si no se define role_type, se infiere desde groups/permisos.
    """
    ensure_default_role_groups()
    normalized_role_type = _normalize_role_type(role_type)

    if normalized_role_type and normalized_role_type not in UserRoleType.CHOICES:
        raise serializers.ValidationError(
            {
                "role_type": (
                    "Tipo de usuario inválido. Use: administrador, estandar o personalizado."
                )
            }
        )

    if normalized_role_type is None:
        has_groups = len(groups) > 0
        has_direct_perms = len(user_permissions) > 0
        if has_groups and has_direct_perms:
            raise serializers.ValidationError(
                {
                    "groups": (
                        "Un usuario no puede tener grupo y permisos directos al mismo tiempo."
                    ),
                    "user_permissions": (
                        "Si usa grupos, debe remover los permisos directos."
                    ),
                }
            )
        if has_groups:
            normalized_role_type = UserRoleType.ESTANDAR
        elif has_direct_perms:
            normalized_role_type = UserRoleType.PERSONALIZADO
        else:
            normalized_role_type = UserRoleType.ESTANDAR

    if normalized_role_type == UserRoleType.PERSONALIZADO:
        if groups:
            raise serializers.ValidationError(
                {"groups": "Los usuarios personalizados no pueden pertenecer a grupos."}
            )
        return RoleConfigResult(
            role_type=normalized_role_type,
            groups=[],
            user_permissions=list(user_permissions),
            is_staff=False,
            is_superuser=False,
        )

    role_group = _get_or_create_role_group(
        normalized_role_type, db_alias=DEFAULT_AUTH_DB
    )
    if user_permissions:
        raise serializers.ValidationError(
            {
                "user_permissions": (
                    "Los usuarios con grupo no pueden tener permisos directos."
                )
            }
        )

    return RoleConfigResult(
        role_type=normalized_role_type,
        groups=[role_group],
        user_permissions=[],
        is_staff=normalized_role_type == UserRoleType.ADMINISTRADOR,
        is_superuser=normalized_role_type == UserRoleType.ADMINISTRADOR,
    )


def assign_role_config_to_user_in_tenant(user, role_config: RoleConfigResult) -> None:
    """
    Asigna grupos/permisos del usuario en la BD tenant.

    El router envía ``users_user_groups`` / ``users_user_user_permissions`` a la BD
    de la empresa, pero ``resolve_role_configuration`` obtiene grupos de ``default``.
    Usar ``user.groups.set()`` con PKs de default provoca IntegrityError en tenant
    (FK a auth_group inexistente o PK distinto).
    """
    from ewoa.core.services.company_db_resolver import get_company_db_name

    empresa_id = getattr(user, "empresa_id", None)
    if not empresa_id:
        user.groups.set(role_config.groups)
        user.user_permissions.set(role_config.user_permissions)
        return

    db_name = get_company_db_name(int(empresa_id))
    if not db_name or db_name == DEFAULT_AUTH_DB:
        user.groups.set(role_config.groups)
        user.user_permissions.set(role_config.user_permissions)
        return

    ensure_company_role_groups(db_name)

    from ewoa.users.models import User as TenantUser
    from ewoa.users.utils import sync_user_to_company_db

    if not TenantUser.objects.using(db_name).filter(pk=user.pk).exists():
        sync_user_to_company_db(user)
    if not TenantUser.objects.using(db_name).filter(pk=user.pk).exists():
        logger.warning(
            "Omitiendo grupos en tenant %s: users_user id=%s (%s) no existe",
            db_name,
            user.pk,
            getattr(user, "username", ""),
        )
        return

    group_through = user.groups.through
    perm_through = user.user_permissions.through
    group_through.objects.using(db_name).filter(user_id=user.pk).delete()
    perm_through.objects.using(db_name).filter(user_id=user.pk).delete()

    if role_config.groups:
        tenant_group_ids = [
            Group.objects.using(db_name).get(name=group.name).pk
            for group in role_config.groups
        ]
        group_through.objects.using(db_name).bulk_create(
            [
                group_through(user_id=user.pk, group_id=group_id)
                for group_id in tenant_group_ids
            ],
            ignore_conflicts=True,
        )

    if role_config.user_permissions:
        tenant_perm_ids = []
        for perm in role_config.user_permissions:
            tenant_perm_ids.append(
                Permission.objects.using(db_name)
                .get(
                    content_type__app_label=perm.content_type.app_label,
                    content_type__model=perm.content_type.model,
                    codename=perm.codename,
                )
                .pk
            )
        perm_through.objects.using(db_name).bulk_create(
            [
                perm_through(user_id=user.pk, permission_id=permission_id)
                for permission_id in tenant_perm_ids
            ],
            ignore_conflicts=True,
        )
