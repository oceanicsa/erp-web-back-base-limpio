"""Campaña Te extrañamos: última compra y frecuencia máxima."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from ewoa.common.models.tercero import TerceroEmail
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import DocumentoFactory, TipoDocumentoFactory
from ewoa.marketing.models.base import TipoCampaniaChoices
from ewoa.marketing.models.configuracion import ConfiguracionMarketing
from ewoa.marketing.models.cupon import Cupon
from ewoa.marketing.models.envio import EnvioMarketing
from ewoa.marketing.services.marketing_cupo_service import CupoMarketing
from ewoa.marketing.services.motor_campanias_service import ejecutar_campanias
from ewoa.marketing.tests.factories import (
    EnvioMarketingFactory,
    PlantillaMensajeMarketingFactory,
    ReglaCampaniaFactory,
)

pytestmark = pytest.mark.django_db

RUTA_CUPO = "ewoa.marketing.services.motor_campanias_service.obtener_cupo_marketing"
RUTA_SES = "ewoa.marketing.services.envio_marketing_service.enviar_correo_ses"


def _cupo() -> CupoMarketing:
    return CupoMarketing(
        activo=True,
        limite=100,
        consumo=0,
        consumo_dia=0,
        tope_diario=None,
        disponibles=100,
        puede_enviar=True,
        funcionalidades={
            "fecha_especial": True,
            "te_extranamos": True,
            "cupones_visitas": True,
        },
    )


@pytest.fixture
def configuracion_activa():
    config = ConfiguracionMarketing.obtener()
    config.remitente_email = "ventas@mitienda.test.com"
    config.save()
    return config


def _regla_inactividad(dias=30, frecuencia=30):
    plantilla = PlantillaMensajeMarketingFactory(
        tipo_campania=TipoCampaniaChoices.INACTIVIDAD
    )
    return ReglaCampaniaFactory(
        tipo=TipoCampaniaChoices.INACTIVIDAD,
        plantilla=plantilla,
        dias_inactividad=dias,
        frecuencia_maxima_dias=frecuencia,
    )


def _factura(cliente, dias_atras, anulado=False):
    return DocumentoFactory(
        tercero=cliente,
        tipo_de_documento=TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
        ),
        fecha=timezone.localdate() - timedelta(days=dias_atras),
        anulado=anulado,
    )


def test_inactividad_selecciona_cliente_sin_compras_recientes(
    configuracion_activa, cliente
):
    TerceroEmail.objects.create(tercero=cliente, email="inactivo@test.com")
    _factura(cliente, dias_atras=45)
    _regla_inactividad(dias=30)

    with patch(RUTA_CUPO, return_value=_cupo()), patch(RUTA_SES, return_value="ses-1"):
        resumen = ejecutar_campanias(empresa_id=1, empresa_nombre="Mi Tienda")

    assert resumen["total_enviados"] == 1
    assert Cupon.objects.count() == 0


def test_inactividad_omite_cliente_con_compra_reciente(configuracion_activa, cliente):
    TerceroEmail.objects.create(tercero=cliente, email="activo@test.com")
    _factura(cliente, dias_atras=5)
    _regla_inactividad(dias=30)

    with patch(RUTA_CUPO, return_value=_cupo()), patch(RUTA_SES) as ses:
        resumen = ejecutar_campanias(empresa_id=1)

    assert ses.call_count == 0
    assert resumen["total_enviados"] == 0
    assert Cupon.objects.count() == 0


def test_inactividad_omite_cliente_sin_facturas(configuracion_activa, cliente):
    TerceroEmail.objects.create(tercero=cliente, email="nunca@test.com")
    _regla_inactividad(dias=30)

    with patch(RUTA_CUPO, return_value=_cupo()), patch(RUTA_SES) as ses:
        ejecutar_campanias(empresa_id=1)

    assert ses.call_count == 0
    assert Cupon.objects.count() == 0


def test_inactividad_ignora_factura_anulada(configuracion_activa, cliente):
    TerceroEmail.objects.create(tercero=cliente, email="anulado@test.com")
    _factura(cliente, dias_atras=60, anulado=True)
    _regla_inactividad(dias=30)

    with patch(RUTA_CUPO, return_value=_cupo()), patch(RUTA_SES) as ses:
        ejecutar_campanias(empresa_id=1)

    assert ses.call_count == 0


def test_inactividad_respeta_frecuencia_maxima(configuracion_activa, cliente):
    TerceroEmail.objects.create(tercero=cliente, email="frecuente@test.com")
    _factura(cliente, dias_atras=90)
    regla = _regla_inactividad(dias=30, frecuencia=60)
    envio = EnvioMarketingFactory(
        regla=regla,
        tercero=cliente,
        exito=True,
        periodo_clave="inactividad-previo",
        email="frecuente@test.com",
    )
    EnvioMarketing.objects.filter(pk=envio.pk).update(
        created_at=timezone.now() - timedelta(days=20)
    )

    with patch(RUTA_CUPO, return_value=_cupo()), patch(RUTA_SES) as ses:
        ejecutar_campanias(empresa_id=1)

    assert ses.call_count == 0
    assert Cupon.objects.count() == 0


def test_inactividad_periodo_clave_mes_calendario(configuracion_activa, cliente):
    TerceroEmail.objects.create(tercero=cliente, email="periodo@test.com")
    _factura(cliente, dias_atras=45)
    _regla_inactividad(dias=30)

    hoy = timezone.localdate()
    periodo_esperado = f"inactividad-{hoy.year}-{hoy.month:02d}"

    with patch(RUTA_CUPO, return_value=_cupo()), patch(RUTA_SES, return_value="ses-1"):
        ejecutar_campanias(empresa_id=1)

    envio = EnvioMarketing.objects.get()
    assert envio.periodo_clave == periodo_esperado
