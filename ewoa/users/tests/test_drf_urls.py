import pytest
from django.urls import resolve, reverse

from ewoa.users.api.views import GoogleLoginView
from ewoa.users.models import User

pytestmark = pytest.mark.django_db


def test_google_login_url_con_barra_final():
    match = resolve("/api/auth/google-login/")
    assert match.func.view_class is GoogleLoginView


def test_user_detail(user: User):
    assert (
        reverse("api:user-detail", kwargs={"username": user.username})
        == f"/api/users/{user.username}/"
    )
    assert resolve(f"/api/users/{user.username}/").view_name == "api:user-detail"


def test_user_list():
    assert reverse("api:user-list") == "/api/users/"
    assert resolve("/api/users/").view_name == "api:user-list"


def test_user_me():
    assert reverse("api:user-me") == "/api/users/me/"
    assert resolve("/api/users/me/").view_name == "api:user-me"
