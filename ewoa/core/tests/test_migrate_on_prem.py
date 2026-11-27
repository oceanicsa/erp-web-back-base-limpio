from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.test import override_settings

from ewoa.core.services.on_prem_catalog_seed import ON_PREM_CATALOG_COMMANDS


@pytest.mark.django_db
@override_settings(ERP_SINGLE_TENANT=True)
def test_migrate_on_prem_invoca_migrate_y_catalogos():
    with patch(
        "ewoa.core.services.on_prem_catalog_seed.call_command"
    ) as mock_call:
        call_command("migrate_on_prem", skip_triggers=True)
        mock_call.assert_any_call("migrate", noinput=True)
        for name in ON_PREM_CATALOG_COMMANDS:
            mock_call.assert_any_call(name)


@pytest.mark.django_db
def test_migrate_on_prem_rechaza_sin_single_tenant():
    with override_settings(ERP_SINGLE_TENANT=False):
        with pytest.raises(Exception, match="ERP_SINGLE_TENANT"):
            call_command("migrate_on_prem")


@pytest.mark.django_db
@override_settings(ERP_SINGLE_TENANT=False)
def test_migrate_on_prem_force_sin_single_tenant():
    with patch(
        "ewoa.core.services.on_prem_catalog_seed.call_command"
    ) as mock_call:
        call_command("migrate_on_prem", force=True, skip_triggers=True)
        mock_call.assert_any_call("migrate", noinput=True)