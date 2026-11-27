"""Comprobaciones según modo on-prem / base limpia."""

from django.conf import settings
from django.utils.translation import gettext_lazy as _

from ewoa.inventory.errors.errores_faclatam import FaclatamValidationError


def is_single_tenant_mode() -> bool:
    return bool(getattr(settings, "ERP_SINGLE_TENANT", False))


def admin_integration_habilitada() -> bool:
    return bool(getattr(settings, "ERP_ADMIN_INTEGRATION_ENABLED", False))


def assert_admin_integration_enabled() -> None:
    if admin_integration_habilitada():
        return
    raise ValueError(
        "Integración con erp-web-admin-back deshabilitada "
        "(ERP_ADMIN_INTEGRATION_ENABLED=false)."
    )


def facturacion_electronica_habilitada() -> bool:
    return bool(getattr(settings, "ERP_FACTURACION_ELECTRONICA_ENABLED", False))


def assert_facturacion_electronica_enabled() -> None:
    if facturacion_electronica_habilitada():
        return
    raise FaclatamValidationError(
        campo="facturacion_electronica",
        mensaje=str(
            _(
                "La facturación electrónica está deshabilitada; "
                "no se enviará ningún documento a la DIAN."
            )
        ),
    )