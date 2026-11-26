"""Facturas detalladas POS ↔ resumen ventas del mismo alcance."""

from __future__ import annotations

import pytest

from ewoa.pos.services.facturas_detalladas_pos_service import (
    FacturasDetalladasPosParams,
    FacturasDetalladasPosService,
)
from ewoa.pos.services.resumen_ventas_pos_service import ResumenVentasPosService
from ewoa.tests.informes_coherencia.assertions import assert_montos_equivalentes


def _params_detalladas(esc) -> FacturasDetalladasPosParams:
    return FacturasDetalladasPosParams(
        fecha_inicial=esc["fecha"],
        fecha_final=esc["fecha"],
        bodega_id=esc["bodega"].id,
        tipos_doc=(esc["tipo_fv"].id,),
        formas_pago=(),
        facturas_sin_pagar=False,
        documentos_sin_enviar_dian=False,
    )


@pytest.mark.django_db
@pytest.mark.unit
def test_facturas_detalladas_ventas_netas_coincide_resumen_pos(
    escenario_pos_dia_cerrado,
):
    esc = escenario_pos_dia_cerrado
    user = esc["user"]
    resumen = ResumenVentasPosService.obtener_resumen(
        user, esc["fecha"], esc["bodega"].id
    )
    netas_resumen = resumen["data"]["ventas_netas"]["total"]

    det = FacturasDetalladasPosService.generar(user, _params_detalladas(esc))["data"]
    netas_det = det["resumen"]["ventas_netas"]["total"]

    assert_montos_equivalentes(
        netas_resumen,
        netas_det,
        etiqueta="resumen POS vs facturas detalladas",
    )
    assert_montos_equivalentes(
        netas_det,
        float(esc["monto_neto"]),
    )


@pytest.mark.django_db
@pytest.mark.unit
def test_facturas_detalladas_facturacion_neta_coincide_resumen(
    escenario_pos_dia_cerrado,
):
    esc = escenario_pos_dia_cerrado
    user = esc["user"]
    res_fac = ResumenVentasPosService.obtener_resumen(
        user, esc["fecha"], esc["bodega"].id
    )["data"]["facturacion"]["facturacion_neta"]
    det_fac = FacturasDetalladasPosService.generar(user, _params_detalladas(esc))[
        "data"
    ]["resumen"]["facturacion"]["facturacion_neta"]
    assert_montos_equivalentes(res_fac, det_fac, etiqueta="facturación neta")


@pytest.mark.django_db
@pytest.mark.unit
def test_facturas_detalladas_con_nc_coincide_resumen(escenario_pos_fv_y_nc):
    esc = escenario_pos_fv_y_nc
    user = esc["user"]
    params = FacturasDetalladasPosParams(
        fecha_inicial=esc["fecha"],
        fecha_final=esc["fecha"],
        bodega_id=esc["bodega"].id,
        tipos_doc=(esc["tipo_fv"].id, esc["tipo_nc"].id),
        formas_pago=(),
        facturas_sin_pagar=False,
        documentos_sin_enviar_dian=False,
    )
    resumen = ResumenVentasPosService.obtener_resumen(
        user, esc["fecha"], esc["bodega"].id
    )
    det = FacturasDetalladasPosService.generar(user, params)["data"]

    assert_montos_equivalentes(
        resumen["data"]["ventas_netas"]["total"],
        det["resumen"]["ventas_netas"]["total"],
    )
    assert_montos_equivalentes(
        resumen["data"]["notas_credito"]["total"],
        det["resumen"]["notas_credito"]["total"],
    )
    assert_montos_equivalentes(
        det["resumen"]["ventas_netas"]["total"],
        float(esc["monto_neto"]),
    )
