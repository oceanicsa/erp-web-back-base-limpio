"""Fixtures compartidas para tests CxP."""

import pytest
from django.core.management import call_command


@pytest.fixture(scope="session")
def django_db_setup(
    django_db_setup, django_db_blocker
):  # pylint: disable=redefined-outer-name,unused-argument
    """Tras migrar, aplica SQL de saldos CxP con commit real (no dentro del atomic de cada test)."""
    with django_db_blocker.unblock():
        call_command("instalar_trigger_verificar_totales")
        call_command("instalar_trigger_saldos_cxp")
