"""Resumen ventas ERP: total general vs suma prorrateada por formas de pago."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import EstadoEdicionChoices
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    NaturalezaChoices,
)
from ewoa.inventory.services.resumen_ventas_service import (
    ResumenVentasParamsDTO,
    ResumenVentasService,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    DocumentoPagoFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.tests.informes_coherencia.assertions import assert_montos_equivalentes


@pytest.mark.django_db
@pytest.mark.unit
def test_resumen_erp_formas_pago_suma_cuadra_con_total_general():
    bodega = BodegaFactory()
    tipo = TipoDocumentoFactory(
        codigo="FE",
        naturaleza=NaturalezaChoices.SALIDA,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
    )
    forma_a = FormaDePagoFactory(descripcion="Efectivo ERP")
    forma_b = FormaDePagoFactory(descripcion="Tarjeta ERP")
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        anulado=False,
        fecha=date(2026, 6, 10),
        tot_gran_total=Decimal("200000"),
    )
    DocumentoItemFactory(
        documento=doc,
        bodega=bodega,
        cantidad=Decimal("1"),
        tot_gran_total=Decimal("200000"),
    )
    DocumentoPagoFactory(documento=doc, forma_pago=forma_a, valor_pago=Decimal("80000"))
    DocumentoPagoFactory(
        documento=doc, forma_pago=forma_b, valor_pago=Decimal("120000")
    )

    params = ResumenVentasParamsDTO(
        fecha_desde="2026-06-01",
        fecha_hasta="2026-06-30",
        agrupado_por="producto",
        documento_ids=[tipo.id],
        bodega_ids=[bodega.id],
        incluir_impuestos=True,
    )
    datos = ResumenVentasService.calcular_datos_reporte(params)
    total_general = datos.totales.total_general
    formas = datos.formas_pago_totales.get("items") or []
    suma_formas = sum(Decimal(str(x["valor"])) for x in formas)

    assert_montos_equivalentes(
        total_general,
        suma_formas,
        tol=Decimal("0.05"),
        etiqueta="ERP total_general vs formas_pago",
    )


@pytest.mark.django_db
@pytest.mark.unit
def test_resumen_erp_suma_filas_cuadra_total_general():
    bodega = BodegaFactory()
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        anulado=False,
        fecha=date(2026, 6, 15),
        tot_gran_total=Decimal("90000"),
    )
    DocumentoItemFactory(documento=doc, bodega=bodega, tot_gran_total=Decimal("90000"))
    params = ResumenVentasParamsDTO(
        fecha_desde="2026-06-01",
        fecha_hasta="2026-06-30",
        agrupado_por="producto",
        documento_ids=[tipo.id],
        bodega_ids=[bodega.id],
        incluir_impuestos=True,
    )
    datos = ResumenVentasService.calcular_datos_reporte(params)
    suma_filas = sum((v.total for v in datos.ventas_dto), Decimal("0"))
    assert_montos_equivalentes(datos.totales.total_general, suma_filas)


@pytest.mark.django_db
@pytest.mark.unit
def test_resumen_erp_restar_nc_reduce_total_general():
    from ewoa.inventory.tests.factories import ProductoFactory

    bodega = BodegaFactory()
    producto = ProductoFactory()
    tipo_fv = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    )
    tipo_nc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
    )
    fv = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        fecha=date(2026, 6, 20),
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
        fecha=date(2026, 6, 21),
        factura_origen=fv,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        anulado=False,
        tot_gran_total=Decimal("20000"),
    )
    DocumentoItemFactory(
        documento=nc,
        producto=producto,
        bodega=bodega,
        tot_gran_total=Decimal("20000"),
    )
    base_params = dict(
        fecha_desde="2026-06-01",
        fecha_hasta="2026-06-30",
        agrupado_por="producto",
        documento_ids=[tipo_fv.id],
        bodega_ids=[bodega.id],
        incluir_impuestos=True,
    )
    sin_nc = ResumenVentasService.calcular_datos_reporte(
        ResumenVentasParamsDTO(**base_params, restar_notas_credito=False)
    )
    con_nc = ResumenVentasService.calcular_datos_reporte(
        ResumenVentasParamsDTO(**base_params, restar_notas_credito=True)
    )
    assert_montos_equivalentes(sin_nc.totales.total_general, Decimal("100000"))
    assert_montos_equivalentes(con_nc.totales.total_general, Decimal("80000"))
