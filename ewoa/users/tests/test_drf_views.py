import pytest
from django.test import RequestFactory

from ewoa.users.api.views import UserViewSet
from ewoa.users.models import User

pytestmark = pytest.mark.django_db


class TestUserViewSet:
    def test_get_queryset(self, user: User, rf: RequestFactory):
        view = UserViewSet()
        request = rf.get("/fake-url/")
        request.user = user

        view.request = request

        assert user in view.get_queryset()

    def test_me(self, user: User, rf: RequestFactory):
        view = UserViewSet()
        request = rf.get("/fake-url/")
        request.user = user

        view.request = request

        response = view.me(request)

        assert response.data["username"] == user.username
        assert response.data["email"] == user.email
        assert response.data["name"] == user.name
        assert response.data["id"] == user.id
        assert response.data["user_permissions"] == []
        assert response.data["groups"] == []
        assert response.data["last_login"] == user.last_login
        assert response.data["is_superuser"] == user.is_superuser
        assert response.data["is_staff"] == user.is_staff
        assert response.data["is_active"] == user.is_active
        assert response.data["first_name"] == user.first_name
        assert response.data["last_name"] == user.last_name
        # date_joined se serializa como string ISO 8601 con zona horaria
        assert "date_joined" in response.data
        assert isinstance(response.data["date_joined"], str)
        assert response.data["logo"] == user.logo
        assert response.data["empresa"] == user.empresa_id
        assert response.data["bodega"] == user.bodega_id
