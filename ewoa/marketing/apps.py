from django.apps import AppConfig


class MarketingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "ewoa.marketing"
    label = "marketing"
    verbose_name = "Servicio al Cliente"

    def ready(self) -> None:
        from ewoa.marketing import signals  # noqa: F401
