"""Dashboard restante: mensuales, tendencia, categorías, top bodegas vs datos base."""

from __future__ import annotations

from decimal import Decimal

import pytest
from django.db.models import Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    DocumentoItem,
    EstadoEdicionChoices,
    EstadoPagoChoices,
)
from ewoa.inventory.services.dashboard_service import DashboardService
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    GrupoFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.tests.informes_coherencia.assertions import assert_montos_equivalentes


@pytest.mark.django_db
@pytest.mark.unit
def test_dashboard_ventas_mensuales_mes_actual_cuadra_kpi_bodega():
    hoy = timezone.now().date()
    PeriodoFactory(anio=hoy.year, mes=hoy.month, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True, maneja_existencias=True)
    producto = ProductoFactory(activo=True, maneja_existencias=True)
    tipo_fv = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        fecha=hoy,
        estado_pago=EstadoPagoChoices.PAGADO,
        anulado=False,
        tot_gran_total=Decimal("42000"),
    )
    DocumentoItemFactory(
        documento=doc,
        producto=producto,
        bodega=bodega,
        tot_gran_total=Decimal("42000"),
    )

    kpi = DashboardService.obtener_ventas_kpi(bodega_id=bodega.id)
    mensuales = DashboardService.obtener_ventas_mensuales(meses=12, bodega_id=bodega.id)
    mes_actual = next(
        (
            m
            for m in mensuales
            if m["anio"] == hoy.year and m["mes_numero"] == hoy.month
        ),
        None,
    )
    assert mes_actual is not None
    assert_montos_equivalentes(
        mes_actual["total"],
        kpi["mes"],
        etiqueta="ventas_mensuales[m] vs KPI mes",
    )


@pytest.mark.django_db
@pytest.mark.unit
def test_dashboard_tendencia_total_actual_cuadra_suma_cantidades():
    hoy = timezone.now().date()
    PeriodoFactory(anio=hoy.year, mes=hoy.month, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    producto = ProductoFactory(activo=True)
    tipo_fv = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        fecha=hoy,
        anulado=False,
        tot_gran_total=Decimal("1000"),
    )
    DocumentoItemFactory(
        documento=doc,
        producto=producto,
        bodega=bodega,
        cantidad=Decimal("7"),
        tot_gran_total=Decimal("1000"),
    )

    tend = DashboardService.obtener_tendencia_ventas_general(
        mes=hoy.month, anio=hoy.year, bodega_id=bodega.id
    )
    manual = DocumentoItem.objects.filter(
        bodega_id=bodega.id,
        documento__tipo_de_documento=tipo_fv,
        documento__anulado=False,
        documento__fecha__gte=hoy.replace(day=1),
        documento__fecha__lte=hoy,
    ).aggregate(t=Coalesce(Sum("cantidad"), Decimal("0")))["t"]
    assert_montos_equivalentes(tend["total_actual"], float(manual))


@pytest.mark.django_db
@pytest.mark.unit
def test_dashboard_categorias_valor_cuadra_items_grupo():
    bodega = BodegaFactory(activo=True)
    grupo = GrupoFactory(descripcion="Grupo coh dash")
    producto = ProductoFactory(activo=True, grupo=grupo)
    tipo_fv = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        anulado=False,
        tot_gran_total=Decimal("15000"),
    )
    DocumentoItemFactory(
        documento=doc,
        producto=producto,
        bodega=bodega,
        tot_gran_total=Decimal("15000"),
    )

    manual = DocumentoItem.objects.filter(
        producto__grupo=grupo,
        documento__tipo_de_documento=tipo_fv,
        documento__anulado=False,
        bodega_id=bodega.id,
    ).aggregate(t=Coalesce(Sum("tot_gran_total"), Decimal("0")))["t"]

    cats = DashboardService.obtener_categorias_inventario(
        limite=20, bodega_id=bodega.id
    )
    fila = next(c for c in cats if c["nombre"] == grupo.descripcion)
    assert_montos_equivalentes(fila["valor"], float(manual))


@pytest.mark.django_db
@pytest.mark.unit
def test_dashboard_bodegas_top_valor_cuadra_items_bodega():
    bodega = BodegaFactory(activo=True, descripcion="Bodega top coh")
    producto = ProductoFactory(activo=True)
    tipo_fv = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        anulado=False,
        tot_gran_total=Decimal("88000"),
    )
    DocumentoItemFactory(
        documento=doc,
        producto=producto,
        bodega=bodega,
        tot_gran_total=Decimal("88000"),
    )

    manual = DocumentoItem.objects.filter(
        bodega=bodega,
        documento__tipo_de_documento=tipo_fv,
        documento__anulado=False,
    ).aggregate(t=Coalesce(Sum("tot_gran_total"), Decimal("0")))["t"]

    top = DashboardService.obtener_bodegas_top_ventas(limite=5, bodega_id=bodega.id)
    fila = next(b for b in top["bodegas"] if b["id"] == bodega.id)
    assert_montos_equivalentes(fila["valor_ventas"], float(manual))
