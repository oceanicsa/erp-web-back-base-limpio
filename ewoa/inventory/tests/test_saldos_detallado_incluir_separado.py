"""Informe saldos detallado — toggle incluir_separado."""

from datetime import date
from decimal import Decimal

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.inventory.constants.separado_constants import (
    EstadoInventarioCompromisoChoices,
)
from ewoa.inventory.models.separado import DocumentoInventarioCompromiso
from ewoa.inventory.services.saldos_detallado_service import (
    SaldosDetalladoParamsDTO,
    SaldosDetalladoService,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    ProductoFactory,
)
from ewoa.inventory.tests.separado_test_utils import tipo_separado


pytestmark = pytest.mark.django_db


def test_calcular_datos_incluir_separado_muestra_comprometido(rf, admin):
    PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True, maneja_existencias=True)
    producto = ProductoFactory(activo=True, maneja_existencias=True)
    tipo_sep = tipo_separado()
    sep = DocumentoFactory(tipo_de_documento=tipo_sep, fecha=date(2026, 6, 15))
    item = DocumentoItemFactory(
        documento=sep,
        producto=producto,
        bodega=bodega,
        cantidad=Decimal("2"),
    )
    DocumentoInventarioCompromiso.objects.create(
        documento=sep,
        documento_item=item,
        producto=producto,
        bodega=bodega,
        cantidad=Decimal("2"),
        estado=EstadoInventarioCompromisoChoices.ACTIVO,
    )

    request = rf.get("/")
    request.user = admin

    params = SaldosDetalladoParamsDTO(
        fecha_corte="2026-06-30",
        bodegas_ids=[bodega.id],
        metodo_valorizacion="costo_ultimo",
        producto_id=producto.id,
        incluir_separado=True,
        incluir_sin_existencias=True,
    )
    datos = SaldosDetalladoService.calcular_datos(request, params)
    assert datos.incluir_separado is True
    fila = datos.bodegas_data[0]["productos"][0]
    assert fila["comprometido_separado"] == 2.0
    assert datos.total_comprometido_separado == 2.0

    params_off = SaldosDetalladoParamsDTO(
        fecha_corte="2026-06-30",
        bodegas_ids=[bodega.id],
        metodo_valorizacion="costo_ultimo",
        producto_id=producto.id,
        incluir_separado=False,
        incluir_sin_existencias=True,
    )
    datos_off = SaldosDetalladoService.calcular_datos(request, params_off)
    assert "comprometido_separado" not in datos_off.bodegas_data[0]["productos"][0]
