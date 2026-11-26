from django.apps import AppConfig


class IntegracionesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "ewoa.integraciones"
    verbose_name = "Pasarela de integraciones"

    def ready(self) -> None:
        from ewoa.integraciones.services.handlers import registrar_handlers

        registrar_handlers()
