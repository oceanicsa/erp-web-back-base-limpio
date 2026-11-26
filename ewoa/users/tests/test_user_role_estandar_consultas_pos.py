"""Permisos de consulta POS para el rol Estándar."""

import pytest
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType

from ewoa.users.services.user_role_service import (
    ROLE_GROUP_NAMES,
    UserRoleType,
    ensure_default_role_groups,
)


def _estandar_tiene_permiso(app_label: str, codename: str) -> bool:
    ensure_default_role_groups()
    estandar = Group.objects.get(name=ROLE_GROUP_NAMES[UserRoleType.ESTANDAR])
    ct = ContentType.objects.get(
        app_label=app_label, model=_model_from_codename(codename)
    )
    perm = Permission.objects.get(content_type=ct, codename=codename)
    return estandar.permissions.filter(pk=perm.pk).exists()


def _model_from_codename(codename: str) -> str:
    action, model = codename.split("_", 1)
    assert action in {"view", "add", "change", "delete"}
    return model


@pytest.mark.django_db
def test_estandar_puede_ver_configuracion_general():
    assert _estandar_tiene_permiso("core", "view_configuraciongeneral")


@pytest.mark.django_db
def test_estandar_no_puede_modificar_configuracion_general():
    ensure_default_role_groups()
    estandar = Group.objects.get(name=ROLE_GROUP_NAMES[UserRoleType.ESTANDAR])
    ct = ContentType.objects.get(app_label="core", model="configuraciongeneral")
    for codename in (
        "add_configuraciongeneral",
        "change_configuraciongeneral",
        "delete_configuraciongeneral",
    ):
        perm = Permission.objects.get(content_type=ct, codename=codename)
        assert not estandar.permissions.filter(pk=perm.pk).exists()


@pytest.mark.django_db
def test_estandar_no_puede_cambiar_config_nomina():
    assert not _estandar_tiene_permiso("nomina", "change_nominaempresaconfig")


@pytest.mark.django_db
def test_estandar_puede_ver_grupo_producto_vendedor_tercero():
    assert _estandar_tiene_permiso("inventory", "view_grupo")
    assert _estandar_tiene_permiso("inventory", "view_producto")
    assert _estandar_tiene_permiso("common", "view_vendedores")
    assert _estandar_tiene_permiso("common", "view_tercero")
