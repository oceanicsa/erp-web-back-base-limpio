"""Envío de correos de campaña: idempotencia, bajas y registro de errores."""

from unittest.mock import patch

import pytest

from ewoa.common.models.tercero import TerceroEmail
from ewoa.marketing.models.envio import EnvioMarketing
from ewoa.marketing.services.envio_marketing_service import enviar_correo_campania
from ewoa.marketing.tests.factories import OptOutMarketingFactory, ReglaCampaniaFactory

pytestmark = pytest.mark.django_db

RUTA_SES = "ewoa.marketing.services.envio_marketing_service.enviar_correo_ses"


@pytest.fixture
def cliente_con_email(cliente):
    TerceroEmail.objects.create(tercero=cliente, email="cliente@test.com")
    return cliente


def test_envio_exitoso_registra_message_id(cliente_con_email):
    regla = ReglaCampaniaFactory()

    with patch(RUTA_SES, return_value="ses-123") as mock_ses:
        resultado = enviar_correo_campania(
            regla=regla,
            tercero=cliente_con_email,
            email="cliente@test.com",
            periodo_clave="cumple-2026",
            empresa_nombre="Mi Tienda",
        )

    assert resultado.enviado is True
    assert mock_ses.call_count == 1
    envio = EnvioMarketing.objects.get()
    assert envio.exito is True
    assert envio.message_id == "ses-123"


def test_no_se_envia_dos_veces_el_mismo_periodo(cliente_con_email):
    regla = ReglaCampaniaFactory()

    with patch(RUTA_SES, return_value="ses-123"):
        enviar_correo_campania(
            regla=regla,
            tercero=cliente_con_email,
            email="cliente@test.com",
            periodo_clave="cumple-2026",
        )
        segundo = enviar_correo_campania(
            regla=regla,
            tercero=cliente_con_email,
            email="cliente@test.com",
            periodo_clave="cumple-2026",
        )

    assert segundo.enviado is False
    assert segundo.motivo == "ya_enviado"
    assert EnvioMarketing.objects.count() == 1


def test_no_se_envia_a_quien_pidio_la_baja(cliente_con_email):
    OptOutMarketingFactory(email="cliente@test.com")
    regla = ReglaCampaniaFactory()

    with patch(RUTA_SES) as mock_ses:
        resultado = enviar_correo_campania(
            regla=regla,
            tercero=cliente_con_email,
            email="cliente@test.com",
            periodo_clave="cumple-2026",
        )

    assert resultado.enviado is False
    assert resultado.motivo == "opt_out"
    assert mock_ses.call_count == 0
    assert EnvioMarketing.objects.count() == 0


def test_error_de_ses_queda_registrado_sin_marcar_exito(cliente_con_email):
    regla = ReglaCampaniaFactory()

    with patch(RUTA_SES, side_effect=RuntimeError("SES caído")):
        resultado = enviar_correo_campania(
            regla=regla,
            tercero=cliente_con_email,
            email="cliente@test.com",
            periodo_clave="cumple-2026",
        )

    assert resultado.enviado is False
    assert resultado.motivo == "error_envio"
    envio = EnvioMarketing.objects.get()
    assert envio.exito is False
    assert "SES caído" in envio.error
