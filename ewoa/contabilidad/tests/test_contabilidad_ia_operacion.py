"""
Tests resolución operación IA.
"""

from unittest.mock import MagicMock

from ewoa.contabilidad.services.contabilidad_ia_operacion import (
    resolver_operacion_contabilidad_ia,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants


def test_operacion_compra_inventario():
    ctx = MagicMock()
    ctx.es_modo_gasto = False
    ctx.lineas_af = []
    ctx.items = [MagicMock()]
    ctx.clase_documento = TipoDocumentoConstants.CLASE_FACTURA_COMPRA
    assert resolver_operacion_contabilidad_ia(ctx) == "compra_inventario"


def test_operacion_venta():
    ctx = MagicMock()
    ctx.es_modo_gasto = False
    ctx.lineas_af = []
    ctx.items = [MagicMock()]
    ctx.clase_documento = TipoDocumentoConstants.CLASE_FACTURA_VENTA
    assert resolver_operacion_contabilidad_ia(ctx) == "venta"


def test_operacion_gasto_servicio():
    ctx = MagicMock()
    ctx.es_modo_gasto = True
    assert resolver_operacion_contabilidad_ia(ctx) == "gasto_servicio"


def test_operacion_compra_activo():
    ctx = MagicMock()
    ctx.es_modo_gasto = False
    ctx.lineas_af = [MagicMock()]
    ctx.items = []
    assert resolver_operacion_contabilidad_ia(ctx) == "compra_activo"
