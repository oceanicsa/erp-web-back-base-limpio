from django.apps import AppConfig


class InventoryConfig(AppConfig):
    name = "ewoa.inventory"

    def ready(self) -> None:
        from ewoa.inventory.services.documento_interfaz_cxc_cxp_orchestration import (
            patch_interfazar_cxc_cxp_si_aplica,
        )

        patch_interfazar_cxc_cxp_si_aplica()

        # Carga reglas de retención una vez por proceso (idempotente).
        try:
            from ewoa.inventory.services.retenciones.registro_reglas import (
                asegurar_registro_default,
            )

            asegurar_registro_default()
        except Exception:  # pylint: disable=broad-exception-caught
            # No bloquear arranque si el registro falla (p. ej. migrate).
            pass
