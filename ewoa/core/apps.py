from django.apps import AppConfig


class EwoaCoreConfig(AppConfig):
    name = "ewoa.core"

    def ready(self):
        """
        Registrar los signals cuando la aplicación esté lista.
        """
        from django.conf import settings

        import ewoa.core.signals  # noqa: F401  # pylint: disable=unused-import

        mw_acceso = "ewoa.core.middleware_erp_acceso.ErpIngresoBloqueadoMiddleware"
        mw_revoked = "ewoa.users.middleware.RevokedSessionMiddleware"
        if mw_acceso not in settings.MIDDLEWARE and mw_revoked in settings.MIDDLEWARE:
            idx = settings.MIDDLEWARE.index(mw_revoked)
            settings.MIDDLEWARE.insert(idx, mw_acceso)
