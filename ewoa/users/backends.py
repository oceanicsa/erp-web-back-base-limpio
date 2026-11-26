import re

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db.models import Q

User = get_user_model()


def _looks_prefixed_for_admin(username):
    """Username con prefijo empresa (ej. 15_jose) para buscar en BD Admin."""
    if not username or "_" not in username:
        return False
    return bool(re.match(r"^\d+_.+", username.strip()))


class EmailOrUsernameBackend(ModelBackend):
    """
    Backend de autenticación que permite iniciar sesión
    con email o username en todas las vistas.
    Si el username tiene formato empresa_id_nombre (ej. 15_jose), busca también en BD Admin.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get(User.USERNAME_FIELD)

        if username is None or password is None:
            return None

        try:
            user = User.objects.get(
                Q(email__iexact=username) | Q(username__iexact=username)
            )
        except User.DoesNotExist:
            user = None
            if _looks_prefixed_for_admin(username):
                try:
                    from ewoa.core.services.admin_db_service import AdminDbService

                    AdminDbService._ensure_admin_connection()
                    db = AdminDbService.ADMIN_DB_NAME
                    from django.conf import settings

                    if db in settings.DATABASES:
                        user = User.all_objects.using(db).get(
                            Q(email__iexact=username) | Q(username__iexact=username)
                        )
                except (ValueError, User.DoesNotExist):
                    user = None

        if user and user.check_password(password) and self.user_can_authenticate(user):
            return user

        return None

    def get_user(self, user_id):
        try:
            user = User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return None

        return user if self.user_can_authenticate(user) else None
