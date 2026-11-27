import pytest
from django.test import override_settings

from ewoa.core.services.deployment_profile import build_deployment_profile
from ewoa.core.services.deployment_guards import assert_facturacion_electronica_enabled
from ewoa.inventory.errors.errores_faclatam import FaclatamValidationError


@pytest.mark.django_db
def test_deployment_profile_on_prem_defaults():
    with override_settings(
        ERP_SINGLE_TENANT=True,
        ERP_FACTURACION_ELECTRONICA_ENABLED=False,
        ERP_ADMIN_INTEGRATION_ENABLED=False,
    ):
        data = build_deployment_profile()
    assert data["mode"] == "on_prem"
    assert data["single_tenant"] is True
    assert data["facturacion_electronica_habilitada"] is False
    assert data["ui_visible"]["dian"] is False
    assert data["ui_visible"]["cambiar_empresa"] is False
    assert data["ui_visible"]["pos"] is True


def test_fe_guard_blocks_when_disabled():
    with override_settings(ERP_FACTURACION_ELECTRONICA_ENABLED=False):
        with pytest.raises(FaclatamValidationError):
            assert_facturacion_electronica_enabled()