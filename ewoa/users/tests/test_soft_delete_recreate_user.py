"""Recrear usuario tras soft delete: correo reutilizable y cupo de plan."""

import pytest
from django.contrib.auth import get_user_model
from django.test import RequestFactory
from rest_framework.test import APIClient

from ewoa.core.exceptions import PlanValidationError
from ewoa.core.permissions.plan_permissions import RequireCanCreateUserPermission
from ewoa.core.services.plan_validator import (
    SESSION_KEY_PLAN_EMPRESA_ID,
    SESSION_KEY_PLAN_SUSCRIPCION,
    PlanValidator,
    count_users_for_plan_limit,
)
from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.users.api.serializers import UserCreateSerializer
from ewoa.users.tests.factories import UserFactory

User = get_user_model()

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _mock_sync_usuario_tenant(monkeypatch):
    """Evita conexión a BD tenant inexistente en tests unitarios."""
    monkeypatch.setattr(
        "ewoa.users.utils.sync_user_to_company_db",
        lambda user, **kwargs: None,
    )
    monkeypatch.setattr(
        "ewoa.users.services.user_role_service.assign_role_config_to_user_in_tenant",
        lambda user, role_config: None,
    )


def _plan_session(empresa_id, cantidad_usuarios=3):
    return {
        SESSION_KEY_PLAN_EMPRESA_ID: empresa_id,
        SESSION_KEY_PLAN_SUSCRIPCION: {
            "id": 1,
            "titulo": "Plan Test",
            "es_plan_prueba": False,
            "is_trial": False,
            "modulos": [],
            "cantidad_usuarios": cantidad_usuarios,
            "cantidad_folios_iniciales": 0,
            "fecha_expiracion": "2099-12-31",
        },
    }


class TestSoftDeleteRecreateUser:
    def test_all_objects_includes_soft_deleted_user(self):
        user = UserFactory()
        user.is_deleted = True
        user.is_active = False
        user.save(update_fields=["is_deleted", "is_active"])

        assert not User.objects.filter(pk=user.pk).exists()
        assert User.all_objects.filter(pk=user.pk, is_deleted=True).exists()

    def test_create_reuses_soft_deleted_user_with_same_email(self):
        empresa = SuscriptorEmpresaFactory()
        admin = UserFactory(empresa=empresa, is_staff=True)
        email_base = "reutilizar@test.com"
        prefixed_email = f"{empresa.id}_{email_base}"

        deleted = UserFactory(
            empresa=empresa,
            email=prefixed_email,
            username=f"{empresa.id}_reutilizar",
            is_deleted=True,
            is_active=False,
        )
        deleted_id = deleted.id

        rf = RequestFactory()
        request = rf.post("/api/all_users/")
        request.user = admin

        serializer = UserCreateSerializer(
            data={
                "email": email_base,
                "name": "Usuario reactivado",
                "role_type": "estandar",
            },
            context={"request": request},
        )
        assert serializer.is_valid(), serializer.errors
        user = serializer.save()

        assert user.id == deleted_id
        assert user.is_deleted is False
        assert user.is_active is True
        assert user.email == prefixed_email
        assert User.objects.filter(pk=deleted_id).exists()

    def test_plan_permission_allows_create_after_soft_delete(self):
        empresa = SuscriptorEmpresaFactory()
        admin = UserFactory(empresa=empresa, is_staff=True)

        for i in range(2):
            UserFactory(empresa=empresa, email=f"{empresa.id}_user{i}@test.com")

        # admin + 2 = 3 (límite); soft delete libera 1 cupo.
        to_delete = User.objects.filter(empresa=empresa).exclude(pk=admin.pk).first()
        to_delete.is_deleted = True
        to_delete.is_active = False
        to_delete.save(update_fields=["is_deleted", "is_active"])

        rf = RequestFactory()
        request = rf.post("/api/all_users/")
        request.user = admin
        request.session = _plan_session(empresa.id, cantidad_usuarios=3)

        request.plan_validator = PlanValidator(request)

        assert RequireCanCreateUserPermission().has_permission(request, view=None)

    def test_plan_permission_ignores_inactive_users_in_limit(self):
        empresa = SuscriptorEmpresaFactory()
        admin = UserFactory(empresa=empresa, is_staff=True)

        for i in range(3):
            UserFactory(empresa=empresa, email=f"{empresa.id}_active{i}@test.com")

        UserFactory(
            empresa=empresa,
            email=f"{empresa.id}_inactive@test.com",
            is_active=False,
        )
        # admin + 3 activos = 4; el inactivo no consume cupo.
        assert count_users_for_plan_limit(empresa.id) == 4

        rf = RequestFactory()
        request = rf.post("/api/all_users/")
        request.user = admin
        request.session = _plan_session(empresa.id, cantidad_usuarios=5)
        request.plan_validator = PlanValidator(request)

        assert RequireCanCreateUserPermission().has_permission(request, view=None)

    def test_plan_permission_blocks_at_active_user_limit(self):
        empresa = SuscriptorEmpresaFactory()
        admin = UserFactory(empresa=empresa, is_staff=True)

        for i in range(5):
            UserFactory(empresa=empresa, email=f"{empresa.id}_full{i}@test.com")

        rf = RequestFactory()
        request = rf.post("/api/all_users/")
        request.user = admin
        request.session = _plan_session(empresa.id, cantidad_usuarios=5)
        request.plan_validator = PlanValidator(request)

        with pytest.raises(PlanValidationError):
            RequireCanCreateUserPermission().has_permission(request, view=None)

    def test_destroy_then_create_via_api(self):
        from django.contrib.auth.models import Permission
        from django.contrib.contenttypes.models import ContentType

        empresa = SuscriptorEmpresaFactory()
        admin = UserFactory(
            empresa=empresa,
            is_staff=True,
            is_superuser=True,
        )
        content_type = ContentType.objects.get_for_model(User)
        for codename in ("add_user", "delete_user", "change_user", "view_user"):
            admin.user_permissions.add(
                Permission.objects.get(codename=codename, content_type=content_type)
            )

        email_base = "api_reuse@test.com"
        prefixed_email = f"{empresa.id}_{email_base}"
        target = UserFactory(
            empresa=empresa,
            email=prefixed_email,
            username=f"{empresa.id}_api_reuse",
        )

        client = APIClient()
        client.force_authenticate(user=admin)
        session = client.session
        session.update(_plan_session(empresa.id, cantidad_usuarios=3))
        session.save()

        response = client.delete(f"/api/all_users/{target.id}/")
        assert response.status_code == 200

        target.refresh_from_db()
        assert target.is_deleted is True
        assert target.is_active is False

        create_response = client.post(
            "/api/all_users/",
            {
                "email": email_base,
                "name": "Reactivado API",
                "role_type": "estandar",
            },
            format="json",
        )
        assert create_response.status_code == 201, create_response.data
        assert create_response.data["data"]["id"] == target.id

    def test_recreate_sends_existing_user_welcome_not_activation(
        self, monkeypatch
    ):
        from django.contrib.auth.models import Permission
        from django.contrib.contenttypes.models import ContentType

        captured = {}

        def _fake_enviar(**kwargs):
            captured.update(kwargs)

        monkeypatch.setattr(
            "ewoa.common.services.bienvenida_usuario_email.enviar_bienvenida_usuario",
            _fake_enviar,
        )

        empresa = SuscriptorEmpresaFactory()
        admin = UserFactory(
            empresa=empresa,
            is_staff=True,
            is_superuser=True,
        )
        content_type = ContentType.objects.get_for_model(User)
        for codename in ("add_user", "delete_user", "change_user", "view_user"):
            admin.user_permissions.add(
                Permission.objects.get(codename=codename, content_type=content_type)
            )

        email_base = "reactivado_bienvenida@test.com"
        prefixed_email = f"{empresa.id}_{email_base}"
        target = UserFactory(
            empresa=empresa,
            email=prefixed_email,
            username=f"{empresa.id}_reactivado_bienvenida",
        )

        client = APIClient()
        client.force_authenticate(user=admin)
        session = client.session
        session.update(_plan_session(empresa.id, cantidad_usuarios=3))
        session.save()

        assert client.delete(f"/api/all_users/{target.id}/").status_code == 200

        create_response = client.post(
            "/api/all_users/",
            {
                "email": email_base,
                "name": "Reactivado bienvenida",
                "role_type": "estandar",
            },
            format="json",
        )
        assert create_response.status_code == 201, create_response.data
        assert captured.get("include_reset_link") is False
        assert captured.get("email") == email_base


class TestUserUpdateEmailSinPrefijo:
    def test_update_mismo_email_sin_prefijo_es_valido(self):
        empresa = SuscriptorEmpresaFactory()
        email_base = "oceanicsoporte@oceanicsa.com"
        prefixed_email = f"{empresa.id}_{email_base}"
        user = UserFactory(
            empresa=empresa,
            email=prefixed_email,
            username=f"{empresa.id}_oceanicsoporte",
            name="oceanicsoporte",
        )

        serializer = UserCreateSerializer(
            instance=user,
            data={"name": "oceanicsoporte", "email": email_base},
            partial=True,
        )
        assert serializer.is_valid(), serializer.errors
        updated = serializer.save()
        assert updated.email == prefixed_email
        assert updated.name == "oceanicsoporte"

    def test_update_no_falla_si_otro_usuario_tiene_email_sin_prefijo_legacy(self):
        """Regresión: correo sin prefijo de otro usuario no debe bloquear PATCH propio."""
        empresa = SuscriptorEmpresaFactory()
        email_base = "oceanicsoporte@oceanicsa.com"
        prefixed_email = f"{empresa.id}_{email_base}"
        UserFactory(
            empresa=empresa,
            email=email_base,
            username="legacy_oceanicsoporte",
            name="Legacy",
        )
        user = UserFactory(
            empresa=empresa,
            email=prefixed_email,
            username=f"{empresa.id}_oceanicsoporte",
            name="oceanicsoporte",
        )

        serializer = UserCreateSerializer(
            instance=user,
            data={"name": "oceanicsoporte", "email": email_base},
            partial=True,
        )
        assert serializer.is_valid(), serializer.errors
        updated = serializer.save()
        assert updated.email == prefixed_email

    def test_patch_api_mismo_email_sin_prefijo(self):
        empresa = SuscriptorEmpresaFactory()
        admin = UserFactory(empresa=empresa, is_staff=True, is_superuser=True)
        email_base = "logo@test.com"
        prefixed_email = f"{empresa.id}_{email_base}"
        user = UserFactory(
            empresa=empresa,
            email=prefixed_email,
            username=f"{empresa.id}_logo",
            name="Usuario Logo",
        )

        client = APIClient()
        client.force_authenticate(user=admin)
        response = client.patch(
            f"/api/all_users/{user.id}/",
            {"name": "Usuario Logo", "email": email_base},
            format="json",
        )
        assert response.status_code == 200, response.data
        user.refresh_from_db()
        assert user.email == prefixed_email
