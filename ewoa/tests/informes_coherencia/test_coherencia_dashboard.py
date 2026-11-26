"""Dashboard ERP vs documentos / resumen ventas (mismo alcance)."""

from __future__ import annotations

from decimal import Decimal

import pytest
from django.utils import timezone

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import EstadoEdicionChoices, EstadoPagoChoices
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    NaturalezaChoices,
)
from ewoa.inventory.services.dashboard_service import DashboardService
from ewoa.inventory.services.resumen_ventas_service import (
    ResumenVentasParamsDTO,
    ResumenVentasService,
)
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.pos.constants import CONFIG_USA_PROCESO_DIARIO
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.tests.informes_coherencia.assertions import assert_montos_equivalentes


@pytest.mark.django_db
@pytest.mark.unit
def test_dashboard_kpi_hoy_coincide_neto_manual_bodega():
    ConfiguracionGeneral.objects.filter(
        configuracion=CONFIG_USA_PROCESO_DIARIO
    ).delete()
    PosControlDiario.objects.filter(esta_aperturado=True).update(
        esta_aperturado=False
    )
    hoy = timezone.localdate()
    PeriodoFactory(anio=hoy.year, mes=hoy.month, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True, maneja_existencias=True)
    producto = ProductoFactory(activo=True, maneja_existencias=True)

    tipo_fv = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
    )
    tipo_nc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        activo=True,
    )

    fv = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        fecha=hoy,
        estado_pago=EstadoPagoChoices.PAGADO,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        anulado=False,
        tot_gran_total=Decimal("100000"),
    )
    DocumentoItemFactory(
        documento=fv,
        producto=producto,
        bodega=bodega,
        tot_gran_total=Decimal("100000"),
    )
    nc = DocumentoFactory(
        tipo_de_documento=tipo_nc,
        fecha=hoy,
        factura_origen=fv,
        anulado=False,
        tot_gran_total=Decimal("15000"),
    )
    DocumentoItemFactory(
        documento=nc,
        producto=producto,
        bodega=bodega,
        tot_gran_total=Decimal("15000"),
    )

    kpi = DashboardService.obtener_ventas_kpi(bodega_id=bodega.id)
    assert_montos_equivalentes(kpi["hoy"], Decimal("85000"), etiqueta="KPI hoy")

    semana = DashboardService.obtener_ventas_semana(bodega_id=bodega.id)
    punto_hoy = next(x for x in semana if x["fecha"] == hoy.isoformat())
    assert_montos_equivalentes(
        punto_hoy["total"],
        kpi["hoy"],
        etiqueta="ventas_semana[hoy] vs KPI hoy",
    )


@pytest.mark.django_db
@pytest.mark.unit
def test_dashboard_kpi_mes_incluye_mismo_documento_que_resumen_erp():
    hoy = timezone.localdate()
    PeriodoFactory(anio=hoy.year, mes=hoy.month, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    producto = ProductoFactory(activo=True, maneja_existencias=True)
    tipo_fv = TipoDocumentoFactory(
        codigo="FVD",
        naturaleza=NaturalezaChoices.SALIDA,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
    )
    total = Decimal("250000")
    doc = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        fecha=hoy,
        estado_pago=EstadoPagoChoices.PAGADO,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        anulado=False,
        tot_gran_total=total,
    )
    DocumentoItemFactory(
        documento=doc,
        producto=producto,
        bodega=bodega,
        tot_gran_total=total,
    )

    kpi = DashboardService.obtener_ventas_kpi(bodega_id=bodega.id)
    params = ResumenVentasParamsDTO(
        fecha_desde=hoy.isoformat(),
        fecha_hasta=hoy.isoformat(),
        agrupado_por="producto",
        documento_ids=[tipo_fv.id],
        bodega_ids=[bodega.id],
        incluir_impuestos=True,
    )
    datos = ResumenVentasService.calcular_datos_reporte(params)

    assert_montos_equivalentes(
        datos.totales.total_general,
        total,
        etiqueta="resumen ERP total_general",
    )
    assert_montos_equivalentes(
        kpi["mes"],
        float(total),
        etiqueta="dashboard mes vs documento FV",
    )
