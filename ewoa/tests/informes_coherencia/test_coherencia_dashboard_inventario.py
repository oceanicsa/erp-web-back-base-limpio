"""Dashboard: inventario KPI vs saldos; top ventas vs ítems."""

from __future__ import annotations

from calendar import monthrange
from datetime import date
from decimal import Decimal

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import EstadoEdicionChoices, EstadoPagoChoices
from ewoa.inventory.services.dashboard_service import DashboardService
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    ProductoFactory,
    ProductoPrecioFactory,
    SaldoProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.tests.informes_coherencia.assertions import assert_montos_equivalentes


def _fecha_fin_mes(anio: int, mes: int) -> date:
    return date(anio, mes, monthrange(anio, mes)[1])


@pytest.mark.django_db
@pytest.mark.unit
def test_dashboard_inventario_kpi_refleja_saldo_y_precio_lista(monkeypatch):
    anio, mes = 2026, 3
    PeriodoFactory(anio=anio, mes=mes, estado=EstadoPeriodoChoices.ABIERTO)
    monkeypatch.setattr(
        "ewoa.inventory.services.dashboard_service.timezone.localdate",
        lambda: _fecha_fin_mes(anio, mes),
    )
    bodega = BodegaFactory(activo=True, maneja_existencias=True)
    producto = ProductoFactory(
        activo=True, maneja_existencias=True, costo_ultimo=Decimal("10")
    )
    ProductoPrecioFactory(
        producto=producto, numero_precio=1, precio=Decimal("25"), activo=True
    )
    SaldoProductoFactory(
        producto=producto,
        bodega=bodega,
        anio=anio,
        mes=mes,
        saldo_total=Decimal("4"),
        costo_total=Decimal("40"),
    )

    kpi = DashboardService.obtener_inventario_kpi(bodega_id=bodega.id)
    assert_montos_equivalentes(kpi["stock_total"], 4.0)
    assert_montos_equivalentes(kpi["venta_potencial"], 100.0)
    assert_montos_equivalentes(kpi["costo_total"], 40.0)


@pytest.mark.django_db
@pytest.mark.unit
def test_dashboard_top_productos_cuadra_cantidad_vendida_en_documentos():
    hoy = date(2026, 5, 10)
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True, maneja_existencias=True)
    producto = ProductoFactory(
        activo=True, maneja_existencias=True, descripcion="Top coh"
    )
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        fecha=hoy,
        estado_pago=EstadoPagoChoices.PAGADO,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        anulado=False,
        tot_gran_total=Decimal("30000"),
    )
    DocumentoItemFactory(
        documento=doc,
        producto=producto,
        bodega=bodega,
        cantidad=Decimal("3"),
        tot_gran_total=Decimal("30000"),
    )

    top = DashboardService.obtener_productos_mas_vendidos(
        limite=5, mes=5, anio=2026, bodega_id=bodega.id
    )
    assert len(top) >= 1
    fila = next(x for x in top if x["producto_id"] == producto.id)
    assert_montos_equivalentes(fila["cantidad_vendida"], 3.0)
    assert_montos_equivalentes(fila["valor_total"], 30000.0)
