import pytest
from django.db import IntegrityError

from ewoa.contabilidad.tests.factories import (
    TipoComprobanteConsecutivoFactory,
    TipoComprobanteFactory,
)
from ewoa.inventory.tests.factories import BodegaFactory


@pytest.mark.django_db
def test_crea_consecutivo_con_valor_cero():
    registro = TipoComprobanteConsecutivoFactory(consecutivo=0)
    assert registro.consecutivo == 0
    assert registro.tipo_comprobante_id is not None
    assert registro.bodega_id is not None


@pytest.mark.django_db
def test_str_usa_codigo_tipo_y_descripcion_bodega():
    tipo = TipoComprobanteFactory(codigo="FV", descripcion="Factura venta")
    bodega = BodegaFactory(descripcion="Bodega norte", activo=True)
    registro = TipoComprobanteConsecutivoFactory(
        tipo_comprobante=tipo,
        bodega=bodega,
        consecutivo=12,
    )
    assert str(registro) == "FV / Bodega norte: 12"


@pytest.mark.django_db
def test_unicidad_tipo_comprobante_y_bodega():
    tipo = TipoComprobanteFactory()
    bodega = BodegaFactory()
    TipoComprobanteConsecutivoFactory(tipo_comprobante=tipo, bodega=bodega)
    with pytest.raises(IntegrityError):
        TipoComprobanteConsecutivoFactory(tipo_comprobante=tipo, bodega=bodega)
