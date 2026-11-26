"""Tests de requisitos para pago obligatorio QR."""

import pytest

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.tests.factories import FormaDePagoFactory
from ewoa.pos_qr.constants import (
    CONFIG_POS_QR_PAGO_OBLIGATORIO,
    CONFIG_POS_QR_PEDIDOS_HABILITADOS,
)
from ewoa.pos_qr.errors.errores_pasarela_wompi import (
    PasarelaWompiFormaPagoQrFaltanteError,
    PasarelaWompiPedidosQrDeshabilitadosError,
)
from ewoa.pos_qr.errors.errores_qr_order import QrPedidosTipoDocumentoFaltanteError
from ewoa.pos_qr.services.qr_settings import (
    CONFIG_POS_TIPO_DOCUMENTO,
    esta_activando_config_booleana,
    existe_forma_pago_qr,
    tiene_tipo_documento_para_pedidos_qr,
    validar_activacion_pago_obligatorio_qr,
    validar_activacion_pedidos_qr,
    valor_booleano_config_en_lote,
    valor_numerico_config_en_lote,
)


@pytest.mark.django_db
def test_existe_forma_pago_qr():
    assert existe_forma_pago_qr() is False
    FormaDePagoFactory(descripcion="QR", activo=True, para_ventas=True)
    assert existe_forma_pago_qr() is True


@pytest.mark.django_db
def test_validar_activacion_requiere_pedidos_qr():
    FormaDePagoFactory(descripcion="QR", activo=True, para_ventas=True)
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=CONFIG_POS_QR_PEDIDOS_HABILITADOS,
        defaults={"valor_booleano": False},
    )
    with pytest.raises(PasarelaWompiPedidosQrDeshabilitadosError):
        validar_activacion_pago_obligatorio_qr(pedidos_habilitados=False)


@pytest.mark.django_db
def test_validar_activacion_requiere_forma_pago_qr(monkeypatch):
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=CONFIG_POS_QR_PEDIDOS_HABILITADOS,
        defaults={"valor_booleano": True},
    )
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=CONFIG_POS_TIPO_DOCUMENTO,
        defaults={"valor_numero": 1},
    )
    monkeypatch.setattr(
        "ewoa.pos_qr.services.qr_settings.is_pasarela_wompi_lista",
        lambda: True,
    )
    with pytest.raises(PasarelaWompiFormaPagoQrFaltanteError):
        validar_activacion_pago_obligatorio_qr(pedidos_habilitados=True)


def test_valor_numerico_config_en_lote():
    lote = [
        {"configuracion": CONFIG_POS_TIPO_DOCUMENTO, "valor_numero": 42},
    ]
    assert valor_numerico_config_en_lote(lote, CONFIG_POS_TIPO_DOCUMENTO) == 42
    assert valor_numerico_config_en_lote(lote, "otro") is None


@pytest.mark.django_db
def test_validar_activacion_pedidos_qr_requiere_tipo_documento():
    ConfiguracionGeneral.objects.filter(
        configuracion=CONFIG_POS_TIPO_DOCUMENTO
    ).delete()
    with pytest.raises(QrPedidosTipoDocumentoFaltanteError):
        validar_activacion_pedidos_qr()


@pytest.mark.django_db
def test_validar_activacion_pedidos_qr_ok_con_tipo_documento():
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=CONFIG_POS_TIPO_DOCUMENTO,
        defaults={"valor_numero": 1},
    )
    validar_activacion_pedidos_qr()


@pytest.mark.django_db
def test_tiene_tipo_documento_desde_lote():
    ConfiguracionGeneral.objects.filter(
        configuracion=CONFIG_POS_TIPO_DOCUMENTO
    ).delete()
    assert tiene_tipo_documento_para_pedidos_qr(tipo_documento_general=5) is True
    assert tiene_tipo_documento_para_pedidos_qr(tipo_documento_general=None) is False


@pytest.mark.django_db
def test_validar_activacion_pago_obligatorio_requiere_tipo_documento(monkeypatch):
    FormaDePagoFactory(descripcion="QR", activo=True, para_ventas=True)
    ConfiguracionGeneral.objects.filter(
        configuracion=CONFIG_POS_TIPO_DOCUMENTO
    ).delete()
    monkeypatch.setattr(
        "ewoa.pos_qr.services.qr_settings.is_pasarela_wompi_lista",
        lambda: True,
    )
    with pytest.raises(QrPedidosTipoDocumentoFaltanteError):
        validar_activacion_pago_obligatorio_qr(pedidos_habilitados=True)


def test_valor_booleano_config_en_lote():
    lote = [
        {"configuracion": CONFIG_POS_QR_PEDIDOS_HABILITADOS, "valor_booleano": True},
        {"configuracion": CONFIG_POS_QR_PAGO_OBLIGATORIO, "valor_booleano": False},
    ]
    assert (
        valor_booleano_config_en_lote(lote, CONFIG_POS_QR_PEDIDOS_HABILITADOS) is True
    )
    assert valor_booleano_config_en_lote(lote, "otro") is None


@pytest.mark.django_db
def test_esta_activando_config_booleana_pedidos_qr_default_true_sin_fila():
    ConfiguracionGeneral.objects.filter(
        configuracion=CONFIG_POS_QR_PEDIDOS_HABILITADOS
    ).delete()
    assert (
        esta_activando_config_booleana(
            CONFIG_POS_QR_PEDIDOS_HABILITADOS,
            True,
            default_si_ausente=True,
        )
        is False
    )


@pytest.mark.django_db
def test_esta_activando_config_booleana_pedidos_qr_de_false_a_true():
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=CONFIG_POS_QR_PEDIDOS_HABILITADOS,
        defaults={"valor_booleano": False},
    )
    assert (
        esta_activando_config_booleana(
            CONFIG_POS_QR_PEDIDOS_HABILITADOS,
            True,
            default_si_ausente=True,
        )
        is True
    )


@pytest.mark.django_db
def test_esta_activando_config_booleana_pedidos_qr_ya_activo():
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=CONFIG_POS_QR_PEDIDOS_HABILITADOS,
        defaults={"valor_booleano": True},
    )
    assert (
        esta_activando_config_booleana(
            CONFIG_POS_QR_PEDIDOS_HABILITADOS,
            True,
            default_si_ausente=True,
        )
        is False
    )
