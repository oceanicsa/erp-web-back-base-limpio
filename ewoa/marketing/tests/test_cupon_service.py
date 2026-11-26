"""Emisión, validación y redención de cupones."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from ewoa.marketing.errors.errores_marketing import (
    CuponNotFoundError,
    CuponNoValidoError,
    LimiteRedencionesError,
)
from ewoa.marketing.models.base import (
    EstadoCuponChoices,
    TipoCampaniaChoices,
    TipoDescuentoChoices,
)
from ewoa.marketing.services import cupon_service
from ewoa.marketing.tests.factories import CuponFactory, ReglaCampaniaFactory

pytestmark = pytest.mark.django_db


def test_emitir_cupon_usa_los_parametros_de_la_regla(cliente):
    regla = ReglaCampaniaFactory(
        tipo_descuento=TipoDescuentoChoices.VALOR,
        valor_descuento=Decimal("20000.00"),
        vigencia_cupon_dias=10,
    )

    cupon = cupon_service.emitir_cupon(regla, cliente.id)

    assert cupon.tercero_id == cliente.id
    assert cupon.estado == EstadoCuponChoices.EMITIDO
    assert cupon.valor_descuento == Decimal("20000.00")
    assert cupon.vigencia_hasta == timezone.localdate() + timedelta(days=10)
    assert len(cupon.codigo) == cupon_service.LONGITUD_CODIGO


def test_emitir_cupon_respeta_el_limite_de_redenciones(cliente):
    regla = ReglaCampaniaFactory(limite_redenciones_cliente=1)
    CuponFactory(regla=regla, tercero=cliente, estado=EstadoCuponChoices.REDIMIDO)

    with pytest.raises(LimiteRedencionesError):
        cupon_service.emitir_cupon(regla, cliente.id)


def test_validar_cupon_inexistente(cliente):
    with pytest.raises(CuponNotFoundError):
        cupon_service.validar_cupon("NOEXISTE")


def test_validar_cupon_vencido_lo_marca_como_vencido(cliente):
    cupon = CuponFactory(
        tercero=cliente,
        vigencia_desde=timezone.localdate() - timedelta(days=10),
        vigencia_hasta=timezone.localdate() - timedelta(days=1),
    )

    with pytest.raises(CuponNoValidoError):
        cupon_service.validar_cupon(cupon.codigo)

    cupon.refresh_from_db()
    assert cupon.estado == EstadoCuponChoices.VENCIDO


def test_validar_cupon_de_otro_cliente(cliente, proveedor):
    cupon = CuponFactory(tercero=cliente)

    with pytest.raises(CuponNoValidoError):
        cupon_service.validar_cupon(cupon.codigo, tercero_id=proveedor.id)


def test_redimir_cupon_marca_estado_y_fecha(cliente):
    cupon = CuponFactory(tercero=cliente)

    redimido = cupon_service.redimir_cupon(cupon.codigo, tercero_id=cliente.id)

    assert redimido.estado == EstadoCuponChoices.REDIMIDO
    assert redimido.redimido_en is not None


def test_redimir_cupon_dos_veces_falla(cliente):
    cupon = CuponFactory(tercero=cliente)
    cupon_service.redimir_cupon(cupon.codigo)

    with pytest.raises(CuponNoValidoError):
        cupon_service.redimir_cupon(cupon.codigo)


def test_vencer_cupones_expirados(cliente):
    CuponFactory(
        tercero=cliente,
        vigencia_desde=timezone.localdate() - timedelta(days=5),
        vigencia_hasta=timezone.localdate() - timedelta(days=1),
    )
    CuponFactory(tercero=cliente)

    assert cupon_service.vencer_cupones_expirados() == 1


def test_validar_cupon_acepta_codigo_en_minusculas(cliente):
    cupon = CuponFactory(tercero=cliente, codigo="AB12CD34")

    encontrado = cupon_service.validar_cupon("ab12cd34", tercero_id=cliente.id)

    assert encontrado.id == cupon.id


def test_validar_cupon_de_campania_no_es_valido(cliente):
    cupon = CuponFactory(
        tercero=cliente,
        regla=ReglaCampaniaFactory(tipo=TipoCampaniaChoices.FECHA_ESPECIAL),
    )

    with pytest.raises(CuponNoValidoError):
        cupon_service.validar_cupon(cupon.codigo, tercero_id=cliente.id)


def test_validar_cupon_anulado(cliente):
    cupon = CuponFactory(tercero=cliente, estado=EstadoCuponChoices.ANULADO)

    with pytest.raises(CuponNoValidoError):
        cupon_service.validar_cupon(cupon.codigo)


def test_validar_cupon_aun_no_vigente(cliente):
    cupon = CuponFactory(
        tercero=cliente,
        vigencia_desde=timezone.localdate() + timedelta(days=1),
        vigencia_hasta=timezone.localdate() + timedelta(days=8),
    )

    with pytest.raises(CuponNoValidoError):
        cupon_service.validar_cupon(cupon.codigo)


def test_redimir_cupon_asocia_documento(cliente):
    from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
    from ewoa.inventory.tests.factories import DocumentoFactory, TipoDocumentoFactory

    documento = DocumentoFactory(
        tercero=cliente,
        tipo_de_documento=TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
        ),
    )
    cupon = CuponFactory(tercero=cliente)

    redimido = cupon_service.redimir_cupon(
        cupon.codigo, documento_id=documento.id, tercero_id=cliente.id
    )

    assert redimido.documento_redencion_id == documento.id
    assert redimido.estado == EstadoCuponChoices.REDIMIDO
