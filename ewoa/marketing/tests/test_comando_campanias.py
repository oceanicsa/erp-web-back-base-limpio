"""Management command: recorre empresas y no cruza conexiones entre tenants."""

from io import StringIO
from unittest.mock import MagicMock, patch

import pytest
from django.core.management import call_command

pytestmark = pytest.mark.django_db


def test_comando_sin_empresas_no_falla():
    qs = MagicMock()
    qs.filter.return_value = qs
    qs.iterator.return_value = iter([])

    with patch(
        "ewoa.marketing.management.commands.ejecutar_campanias_marketing.SuscriptorEmpresa"
    ) as mock_empresa:
        mock_empresa.objects.using.return_value = qs
        salida = StringIO()
        call_command("ejecutar_campanias_marketing", stdout=salida)

    assert "Total de correos de campaña enviados: 0" in salida.getvalue()


def test_comando_omite_empresa_fuera_de_horario():
    empresa = MagicMock()
    empresa.id = 99
    empresa.razon_social = "Demo"

    qs = MagicMock()
    qs.filter.return_value = qs
    qs.iterator.return_value = iter([empresa])

    with patch(
        "ewoa.marketing.management.commands.ejecutar_campanias_marketing.SuscriptorEmpresa"
    ) as mock_empresa, patch(
        "ewoa.marketing.management.commands.ejecutar_campanias_marketing.CompanyDbResolver"
    ), patch(
        "ewoa.marketing.management.commands.ejecutar_campanias_marketing.set_current_db_name"
    ), patch(
        "ewoa.marketing.management.commands.ejecutar_campanias_marketing.clear_current_db_name"
    ) as clear_db, patch(
        "ewoa.marketing.management.commands.ejecutar_campanias_marketing.obtener_hora_envio_cron",
        return_value=3,
    ), patch(
        "ewoa.marketing.management.commands.ejecutar_campanias_marketing.ejecutar_campanas_automaticas"
    ) as motor, patch(
        "ewoa.marketing.management.commands.ejecutar_campanias_marketing.timezone.localtime"
    ) as localtime:
        mock_empresa.objects.using.return_value = qs
        ahora = MagicMock()
        ahora.hour = 9
        localtime.return_value = ahora
        call_command("ejecutar_campanias_marketing")

    motor.assert_not_called()
    clear_db.assert_called()
