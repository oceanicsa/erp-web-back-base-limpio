"""Grupos/permisos de usuario en BD tenant (M2M vía router)."""

import pytest
from django.contrib.auth.models import Group

from ewoa.users.services.user_role_service import (
    RoleConfigResult,
    UserRoleType,
    assign_role_config_to_user_in_tenant,
    ensure_default_role_groups,
)
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def test_assign_role_config_usa_grupo_default_sin_empresa():
    ensure_default_role_groups()
    user = UserFactory(empresa=None)
    estandar = Group.objects.get(name="Estandar")
    role_config = RoleConfigResult(
        role_type=UserRoleType.ESTANDAR,
        groups=[estandar],
        user_permissions=[],
        is_staff=False,
        is_superuser=False,
    )

    assign_role_config_to_user_in_tenant(user, role_config)

    assert user.groups.filter(name="Estandar").exists()
