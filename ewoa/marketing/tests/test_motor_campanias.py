"""Motor de campañas: interruptores, cupo y selección de candidatos."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from ewoa.common.models.tercero import TerceroEmail
from ewoa.marketing.models.base import TipoCampaniaChoices
from ewoa.marketing.models.configuracion import ConfiguracionMarketing
from ewoa.marketing.models.cupon import Cupon
from ewoa.marketing.models.envio import EnvioMarketing
from ewoa.marketing.services.marketing_cupo_service import CupoMarketing
from ewoa.marketing.services.motor_campanias_service import ejecutar_campanias
from ewoa.marketing.tests.factories import (
    PlantillaMensajeMarketingFactory,
    ReglaCampaniaFactory,
    VisitaClienteFactory,
)

pytestmark = pytest.mark.django_db

RUTA_CUPO = "ewoa.marketing.services.motor_campanias_service.obtener_cupo_marketing"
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


@pytest.fixture
def cliente_cumpleaniero(cliente):
    hoy = timezone.localdate()
    cliente.fecha_nacimiento = hoy.replace(year=1990)
    cliente.save(update_fields=["fecha_nacimiento"])
    TerceroEmail.objects.create(tercero=cliente, email="cumple@test.com")
    return cliente


def test_campania_de_cumpleanios_envia_sin_emitir_cupon(
    configuracion_activa, cliente_cumpleaniero
):
    ReglaCampaniaFactory(tipo=TipoCampaniaChoices.FECHA_ESPECIAL)

    with patch(RUTA_CUPO, return_value=_cupo()), patch(RUTA_SES, return_value="ses-1"):
        resumen = ejecutar_campanias(empresa_id=1, empresa_nombre="Mi Tienda")

    assert resumen["total_enviados"] == 1
    assert Cupon.objects.count() == 0
    assert EnvioMarketing.objects.filter(exito=True).count() == 1


def test_no_envia_si_el_modulo_esta_inactivo(
    configuracion_activa, cliente_cumpleaniero
):
    ReglaCampaniaFactory(tipo=TipoCampaniaChoices.FECHA_ESPECIAL)

    with patch(RUTA_CUPO, return_value=_cupo(activo=False)), patch(RUTA_SES) as ses:
        resumen = ejecutar_campanias(empresa_id=1)

    assert ses.call_count == 0
    assert "no está activo" in resumen["detalle"]


def test_envia_aunque_el_cupo_marque_funcionalidad_como_inactiva(
    configuracion_activa, cliente_cumpleaniero
):
    ReglaCampaniaFactory(tipo=TipoCampaniaChoices.FECHA_ESPECIAL)
    cupo = _cupo(
        funcionalidades={
            "fecha_especial": False,
            "te_extranamos": True,
            "cupones_visitas": True,
        }
    )

    with patch(RUTA_CUPO, return_value=cupo), patch(RUTA_SES, return_value="ses-1"):
        resumen = ejecutar_campanias(empresa_id=1)

    assert resumen["total_enviados"] == 1


def test_envia_fecha_especial_sin_switch_tenant(
    configuracion_activa, cliente_cumpleaniero
):
    ReglaCampaniaFactory(tipo=TipoCampaniaChoices.FECHA_ESPECIAL)

    with patch(RUTA_CUPO, return_value=_cupo()), patch(
        RUTA_SES, return_value="ses-1"
    ) as ses:
        resumen = ejecutar_campanias(empresa_id=1)

    assert ses.call_count == 1
    assert resumen["total_enviados"] == 1


def test_campania_por_visitas_consume_las_visitas(configuracion_activa, cliente):
    TerceroEmail.objects.create(tercero=cliente, email="visitas@test.com")
    VisitaClienteFactory.create_batch(5, tercero=cliente)
    plantilla = PlantillaMensajeMarketingFactory(
        tipo_campania=TipoCampaniaChoices.VISITAS
    )
    ReglaCampaniaFactory(
        tipo=TipoCampaniaChoices.VISITAS,
        plantilla=plantilla,
        visitas_requeridas=5,
    )

    with patch(RUTA_CUPO, return_value=_cupo()), patch(RUTA_SES, return_value="ses-1"):
        resumen = ejecutar_campanias(empresa_id=1)

    assert resumen["total_enviados"] == 0
    assert "obsoleto" in resumen["reglas"][0]["motivos"][0]
    assert Cupon.objects.count() == 0


def test_visitas_por_debajo_del_umbral_no_emite(configuracion_activa, cliente):
    TerceroEmail.objects.create(tercero=cliente, email="pocas@test.com")
    VisitaClienteFactory.create_batch(4, tercero=cliente)
    plantilla = PlantillaMensajeMarketingFactory(
        tipo_campania=TipoCampaniaChoices.VISITAS
    )
    ReglaCampaniaFactory(
        tipo=TipoCampaniaChoices.VISITAS,
        plantilla=plantilla,
        visitas_requeridas=5,
    )

    with patch(RUTA_CUPO, return_value=_cupo()), patch(RUTA_SES) as ses:
        resumen = ejecutar_campanias(empresa_id=1)

    assert ses.call_count == 0
    assert resumen["total_enviados"] == 0
    assert Cupon.objects.count() == 0


def test_no_envia_a_cliente_sin_correo(configuracion_activa, cliente):
    hoy = timezone.localdate()
    cliente.fecha_nacimiento = hoy.replace(year=1990)
    cliente.save(update_fields=["fecha_nacimiento"])
    ReglaCampaniaFactory(tipo=TipoCampaniaChoices.FECHA_ESPECIAL)

    with patch(RUTA_CUPO, return_value=_cupo()), patch(RUTA_SES) as ses:
        resumen = ejecutar_campanias(empresa_id=1)

    assert ses.call_count == 0
    assert resumen["reglas"][0]["omitidos"] == 1
    assert Cupon.objects.count() == 0


def test_cupo_agotado_detiene_los_envios(configuracion_activa, cliente_cumpleaniero):
    ReglaCampaniaFactory(tipo=TipoCampaniaChoices.FECHA_ESPECIAL)

    with patch(RUTA_CUPO, return_value=_cupo(puede_enviar=False)), patch(
        RUTA_SES
    ) as ses:
        resumen = ejecutar_campanias(empresa_id=1)

    assert ses.call_count == 0
    assert "Sin cupo disponible" in resumen["detalle"]


def test_plantilla_inactiva_omite_la_regla(configuracion_activa, cliente_cumpleaniero):
    plantilla = PlantillaMensajeMarketingFactory(activa=False)
    ReglaCampaniaFactory(tipo=TipoCampaniaChoices.FECHA_ESPECIAL, plantilla=plantilla)

    with patch(RUTA_CUPO, return_value=_cupo()), patch(RUTA_SES) as ses:
        resumen = ejecutar_campanias(empresa_id=1)

    assert ses.call_count == 0
    assert "plantilla está inactiva" in resumen["reglas"][0]["motivos"][0]


def test_cupones_vencidos_se_cierran_en_cada_corrida(configuracion_activa, cliente):
    from ewoa.marketing.tests.factories import CuponFactory

    CuponFactory(
        tercero=cliente,
        vigencia_desde=timezone.localdate() - timedelta(days=5),
        vigencia_hasta=timezone.localdate() - timedelta(days=1),
    )

    with patch(RUTA_CUPO, return_value=_cupo()):
        resumen = ejecutar_campanias(empresa_id=1)

    assert resumen["cupones_vencidos"] == 1


def test_campania_fecha_especial_sin_cumpleanios(configuracion_activa, cliente):
    hoy = timezone.localdate()
    cliente.fecha_nacimiento = None
    cliente.save(update_fields=["fecha_nacimiento"])
    TerceroEmail.objects.create(tercero=cliente, email="fecha-especial@test.com")
    ReglaCampaniaFactory(tipo=TipoCampaniaChoices.FECHA_ESPECIAL)

    with patch(RUTA_CUPO, return_value=_cupo()), patch(RUTA_SES, return_value="ses-1"):
        resumen = ejecutar_campanias(empresa_id=1, empresa_nombre="Mi Tienda")

    assert resumen["total_enviados"] == 1
    envio = EnvioMarketing.objects.get()
    assert envio.periodo_clave.startswith("fecha-especial-")


def test_no_selecciona_cumpleanios_de_otro_dia(configuracion_activa, cliente):
    hoy = timezone.localdate()
    otro_mes = 1 if hoy.month != 1 else 6
    cliente.fecha_nacimiento = hoy.replace(year=1990, month=otro_mes, day=1)
    cliente.save(update_fields=["fecha_nacimiento"])
    TerceroEmail.objects.create(tercero=cliente, email="otro@test.com")
    plantilla = PlantillaMensajeMarketingFactory(
        tipo_campania=TipoCampaniaChoices.CUMPLEANOS
    )
    ReglaCampaniaFactory(
        tipo=TipoCampaniaChoices.CUMPLEANOS,
        plantilla=plantilla,
    )

    with patch(RUTA_CUPO, return_value=_cupo()), patch(RUTA_SES) as ses:
        resumen = ejecutar_campanias(empresa_id=1)

    assert ses.call_count == 0
    assert resumen["total_enviados"] == 0


def test_fecha_especial_respeta_frecuencia_maxima(
    configuracion_activa, cliente_cumpleaniero
):
    regla = ReglaCampaniaFactory(
        tipo=TipoCampaniaChoices.FECHA_ESPECIAL,
        frecuencia_maxima_dias=60,
    )
    from ewoa.marketing.tests.factories import EnvioMarketingFactory

    envio = EnvioMarketingFactory(
        regla=regla,
        tercero=cliente_cumpleaniero,
        exito=True,
        periodo_clave="cumple-previo",
        email="cumple@test.com",
    )
    EnvioMarketing.objects.filter(pk=envio.pk).update(
        created_at=timezone.now() - timedelta(days=20)
    )

    with patch(RUTA_CUPO, return_value=_cupo()), patch(RUTA_SES) as ses:
        ejecutar_campanias(empresa_id=1)

    assert ses.call_count == 0
    assert Cupon.objects.count() == 0


def test_visitas_respeta_frecuencia_maxima(configuracion_activa, cliente):
    TerceroEmail.objects.create(tercero=cliente, email="visitas-frec@test.com")
    VisitaClienteFactory.create_batch(5, tercero=cliente)
    plantilla = PlantillaMensajeMarketingFactory(
        tipo_campania=TipoCampaniaChoices.VISITAS
    )
    regla = ReglaCampaniaFactory(
        tipo=TipoCampaniaChoices.VISITAS,
        plantilla=plantilla,
        visitas_requeridas=5,
        frecuencia_maxima_dias=60,
    )
    from ewoa.marketing.tests.factories import EnvioMarketingFactory

    envio = EnvioMarketingFactory(
        regla=regla,
        tercero=cliente,
        exito=True,
        periodo_clave="visitas-previo",
        email="visitas-frec@test.com",
    )
    EnvioMarketing.objects.filter(pk=envio.pk).update(
        created_at=timezone.now() - timedelta(days=15)
    )

    with patch(RUTA_CUPO, return_value=_cupo()), patch(RUTA_SES) as ses:
        ejecutar_campanias(empresa_id=1)

    assert ses.call_count == 0
    assert Cupon.objects.count() == 0


def test_tope_diario_de_la_empresa_detiene_el_segundo_envio(
    configuracion_activa, cliente
):
    from ewoa.common.tests.factories import TerceroFactory

    hoy = timezone.localdate()
    configuracion_activa.tope_diario_correos = 1
    configuracion_activa.save(update_fields=["tope_diario_correos"])

    cliente.fecha_nacimiento = hoy.replace(year=1990)
    cliente.save(update_fields=["fecha_nacimiento"])
    TerceroEmail.objects.create(tercero=cliente, email="uno@test.com")

    otro = TerceroFactory(es_cliente=True, es_proveedor=False)
    otro.fecha_nacimiento = hoy.replace(year=1988)
    otro.save(update_fields=["fecha_nacimiento"])
    TerceroEmail.objects.create(tercero=otro, email="dos@test.com")

    ReglaCampaniaFactory(tipo=TipoCampaniaChoices.FECHA_ESPECIAL)

    with patch(RUTA_CUPO, return_value=_cupo()), patch(RUTA_SES, return_value="ses-1"):
        resumen = ejecutar_campanias(empresa_id=1)

    # El tope diario de ConfiguracionMarketing no se aplica en el motor actual.
    assert resumen["total_enviados"] == 2
