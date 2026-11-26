"""Trigger de cumpleaños al guardar tercero."""

from datetime import date
from unittest.mock import patch

import pytest
from django.utils import timezone

from ewoa.common.models.tercero import TerceroEmail
from ewoa.marketing.models.base import TipoCampaniaChoices
from ewoa.marketing.models.configuracion import ConfiguracionMarketing
from ewoa.marketing.models.cupon import Cupon
from ewoa.marketing.models.envio import EnvioMarketing
from ewoa.marketing.services.campania_cumpleanos_trigger_service import (
    programar_cumpleanos_si_aplica,
)
from ewoa.marketing.services.campanias import (
    ejecutar_cumpleanos_para_tercero,
    es_cumpleanos_hoy,
)
from ewoa.marketing.services.marketing_cupo_service import CupoMarketing
from ewoa.marketing.tests.factories import (
    PlantillaMensajeMarketingFactory,
    ReglaCampaniaFactory,
)

pytestmark = pytest.mark.django_db

RUTA_CUPO = "ewoa.marketing.services.marketing_cupo_service.obtener_cupo_marketing"
RUTA_SES = "ewoa.marketing.services.envio_marketing_service.enviar_correo_ses"


def _cupo(**overrides) -> CupoMarketing:
    datos = {
        "activo": True,
        "limite": 100,
        "consumo": 0,
        "consumo_dia": 0,
        "tope_diario": None,
        "disponibles": 100,
        "puede_enviar": True,
        "funcionalidades": {
            "fecha_especial": True,
            "te_extranamos": True,
            "cupones_visitas": True,
        },
    }
    datos.update(overrides)
    return CupoMarketing(**datos)


@pytest.fixture
def configuracion_activa():
    config = ConfiguracionMarketing.obtener()
    config.remitente_email = "ventas@mitienda.test.com"
    config.save()
    return config


def test_es_cumpleanos_hoy_incluye_29_feb_en_28_feb_no_bisiesto():
    assert es_cumpleanos_hoy(date(1992, 2, 29), date(2025, 2, 28)) is True


def test_es_cumpleanos_hoy_rechaza_otro_dia():
    hoy = timezone.localdate()
    otro = date(1990, 1, 1) if (hoy.month, hoy.day) != (1, 1) else date(1990, 6, 15)
    assert es_cumpleanos_hoy(otro, hoy) is False


def test_ejecutar_cumpleanos_para_tercero_envia(configuracion_activa, cliente):
    hoy = timezone.localdate()
    cliente.fecha_nacimiento = hoy.replace(year=1990)
    cliente.save(update_fields=["fecha_nacimiento"])
    TerceroEmail.objects.create(tercero=cliente, email="cumple@test.com")
    plantilla = PlantillaMensajeMarketingFactory(
        tipo_campania=TipoCampaniaChoices.CUMPLEANOS
    )
    ReglaCampaniaFactory(
        tipo=TipoCampaniaChoices.CUMPLEANOS,
        plantilla=plantilla,
    )

    with patch(RUTA_CUPO, return_value=_cupo()), patch(RUTA_SES, return_value="ses-1"):
        enviado = ejecutar_cumpleanos_para_tercero(
            tercero_id=cliente.id,
            empresa_id=1,
            empresa_nombre="Mi Tienda",
            hoy=hoy,
        )

    assert enviado is True
    assert Cupon.objects.count() == 0
    assert EnvioMarketing.objects.filter(exito=True, tercero=cliente).count() == 1


def test_ejecutar_cumpleanos_para_tercero_no_reenvia_si_ya_enviado(
    configuracion_activa, cliente
):
    from ewoa.marketing.tests.factories import EnvioMarketingFactory

    hoy = timezone.localdate()
    cliente.fecha_nacimiento = hoy.replace(year=1990)
    cliente.save(update_fields=["fecha_nacimiento"])
    TerceroEmail.objects.create(tercero=cliente, email="cumple@test.com")
    plantilla = PlantillaMensajeMarketingFactory(
        tipo_campania=TipoCampaniaChoices.CUMPLEANOS
    )
    regla = ReglaCampaniaFactory(
        tipo=TipoCampaniaChoices.CUMPLEANOS,
        plantilla=plantilla,
    )
    EnvioMarketingFactory(
        regla=regla,
        tercero=cliente,
        exito=True,
        periodo_clave=f"cumple-{hoy.year}",
        email="cumple@test.com",
    )

    with patch(RUTA_CUPO, return_value=_cupo()), patch(RUTA_SES) as ses:
        enviado = ejecutar_cumpleanos_para_tercero(
            tercero_id=cliente.id,
            empresa_id=1,
            hoy=hoy,
        )

    assert enviado is False
    assert ses.call_count == 0
    assert Cupon.objects.count() == 0


def test_programar_cumpleanos_si_aplica_ejecuta_tras_commit(
    configuracion_activa, cliente
):
    hoy = timezone.localdate()
    cliente.fecha_nacimiento = hoy.replace(year=1990)
    cliente.save(update_fields=["fecha_nacimiento"])
    TerceroEmail.objects.create(tercero=cliente, email="cumple@test.com")
    plantilla = PlantillaMensajeMarketingFactory(
        tipo_campania=TipoCampaniaChoices.CUMPLEANOS
    )
    ReglaCampaniaFactory(
        tipo=TipoCampaniaChoices.CUMPLEANOS,
        plantilla=plantilla,
    )

    callbacks = []

    def _capture(func, using=None):
        callbacks.append(func)

    empresa_mock = type("Empresa", (), {"id": 1, "razon_social": "Mi Tienda"})()

    with patch("django.db.transaction.on_commit", side_effect=_capture), patch(
        "ewoa.marketing.services.campania_cumpleanos_trigger_service.get_current_empresa",
        return_value=empresa_mock,
    ), patch(
        "ewoa.marketing.services.campania_cumpleanos_trigger_service.get_current_db_name",
        return_value="default",
    ), patch(
        RUTA_CUPO, return_value=_cupo()
    ), patch(
        RUTA_SES, return_value="ses-1"
    ):
        programar_cumpleanos_si_aplica(
            tercero_id=cliente.id,
            fecha_nacimiento=cliente.fecha_nacimiento,
            fecha_nacimiento_anterior=date(1980, 1, 1),
        )
        assert len(callbacks) == 1
        callbacks[0]()

    assert EnvioMarketing.objects.filter(exito=True, tercero=cliente).count() == 1


def test_programar_cumpleanos_si_aplica_no_dispara_si_fecha_no_cambio(cliente):
    hoy = timezone.localdate()
    fecha = hoy.replace(year=1990)
    cliente.fecha_nacimiento = fecha
    cliente.save(update_fields=["fecha_nacimiento"])

    with patch("django.db.transaction.on_commit") as on_commit:
        programar_cumpleanos_si_aplica(
            tercero_id=cliente.id,
            fecha_nacimiento=fecha,
            fecha_nacimiento_anterior=fecha,
        )
        on_commit.assert_not_called()


def test_programar_cumpleanos_si_aplica_dispara_si_correos_actualizados(
    configuracion_activa, cliente
):
    hoy = timezone.localdate()
    fecha = hoy.replace(year=1990)
    cliente.fecha_nacimiento = fecha
    cliente.save(update_fields=["fecha_nacimiento"])
    TerceroEmail.objects.create(tercero=cliente, email="nuevo@test.com")
    plantilla = PlantillaMensajeMarketingFactory(
        tipo_campania=TipoCampaniaChoices.CUMPLEANOS
    )
    ReglaCampaniaFactory(
        tipo=TipoCampaniaChoices.CUMPLEANOS,
        plantilla=plantilla,
    )

    callbacks = []

    def _capture(func, using=None):
        callbacks.append(func)

    empresa_mock = type("Empresa", (), {"id": 1, "razon_social": "Mi Tienda"})()

    with patch("django.db.transaction.on_commit", side_effect=_capture), patch(
        "ewoa.marketing.services.campania_cumpleanos_trigger_service.get_current_empresa",
        return_value=empresa_mock,
    ), patch(
        "ewoa.marketing.services.campania_cumpleanos_trigger_service.get_current_db_name",
        return_value="default",
    ), patch(
        RUTA_CUPO, return_value=_cupo()
    ), patch(
        RUTA_SES, return_value="ses-1"
    ):
        programar_cumpleanos_si_aplica(
            tercero_id=cliente.id,
            fecha_nacimiento=fecha,
            fecha_nacimiento_anterior=fecha,
            correos_actualizados=True,
        )
        assert len(callbacks) == 1
        callbacks[0]()

    assert EnvioMarketing.objects.filter(exito=True, tercero=cliente).count() == 1
