from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class UsersConfig(AppConfig):
    name = "ewoa.users"
    verbose_name = _("Users")

    def ready(self):
        try:
            import ewoa.users.signals  # noqa F401
        except ImportError:
            pass

        try:
            import ewoa.utils.extensions  # noqa F401
        except ImportError:
            pass
