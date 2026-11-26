"""Sustitución de variables y armado del correo."""

from decimal import Decimal

import pytest

from ewoa.marketing.models.base import TipoCampaniaChoices, TipoDescuentoChoices
from ewoa.marketing.services.plantilla_render_service import (
    construir_valores,
    formatear_descuento,
    reemplazar_variables,
    renderizar_mensaje,
)
from ewoa.marketing.tests.factories import PlantillaMensajeMarketingFactory

pytestmark = pytest.mark.django_db


def test_formatear_descuento_porcentaje():
    assert (
        formatear_descuento(TipoDescuentoChoices.PORCENTAJE, Decimal("15.00")) == "15%"
    )


def test_formatear_descuento_valor_fijo():
    assert (
        formatear_descuento(TipoDescuentoChoices.VALOR, Decimal("20000")) == "$ 20.000"
    )


def test_reemplazar_variables_desconocidas_quedan_vacias():
    texto = "Hola {{cliente}}, código {{inexistente}}."

    assert reemplazar_variables(texto, {"cliente": "Ana"}) == "Hola Ana, código ."


def test_renderizar_mensaje_incluye_cuerpo_y_baja():
    plantilla = PlantillaMensajeMarketingFactory()
    valores = construir_valores(nombre_cliente="Ana", empresa_nombre="Mi Tienda")

    mensaje = renderizar_mensaje(
        plantilla=plantilla,
        valores=valores,
        empresa_nombre="Mi Tienda",
        url_baja="https://erp.test/api/marketing/public/baja/?email=ana@test.com",
    )

    assert "Ana" in mensaje.asunto
    assert "Mi Tienda" in mensaje.html
    assert "cancela tu suscripción" in mensaje.html
    assert "ABC12345" not in mensaje.html
    assert "15%" not in mensaje.html


def test_renderizar_mensaje_aplica_color_primario_de_plantilla():
    plantilla = PlantillaMensajeMarketingFactory(color_primario="#2563EB")
    valores = construir_valores(nombre_cliente="Ana", empresa_nombre="Mi Tienda")

    mensaje = renderizar_mensaje(
        plantilla=plantilla,
        valores=valores,
        empresa_nombre="Mi Tienda",
    )

    assert "#2563EB" in mensaje.html


def test_renderizar_te_extranamos_muestra_dias_inactividad():
    plantilla = PlantillaMensajeMarketingFactory(
        tipo_campania=TipoCampaniaChoices.INACTIVIDAD,
    )
    valores = construir_valores(
        nombre_cliente="Ana",
        empresa_nombre="Mi Tienda",
        dias_inactividad=45,
    )

    mensaje = renderizar_mensaje(
        plantilla=plantilla,
        valores=valores,
        empresa_nombre="Mi Tienda",
    )

    assert "45 días sin visitarnos" in mensaje.html
