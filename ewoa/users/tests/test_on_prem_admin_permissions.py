import pytest
from django.test import override_settings

from ewoa.users.on_prem_permissions import es_administrador_local, tiene_permiso_usuario
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
def test_administrador_local_sin_permiso_django():
    user = UserFactory(is_staff=True, is_superuser=False)
    user.user_permissions.clear()
    with override_settings(ERP_SINGLE_TENANT=True):
        assert es_administrador_local(user)
        assert tiene_permiso_usuario(user, "users.add_user")