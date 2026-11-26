from django.apps import AppConfig


class ContabilidadConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "ewoa.contabilidad"
    label = "contabilidad"
    verbose_name = "Contabilidad"

    def ready(self) -> None:
        from ewoa.contabilidad import signals  # noqa: F401
