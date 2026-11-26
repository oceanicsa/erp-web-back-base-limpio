"""Coherencia POS: resumen día, informe ventas, tirilla cierre."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from django.http import QueryDict

from ewoa.pos.services.informe_tirilla_cierre_service import InformeTirillaCierreService
from ewoa.pos.services.informe_ventas_pos_service import (
    InformeVentasPosParams,
    InformeVentasPosService,
)
from ewoa.pos.services.resumen_ventas_pos_service import ResumenVentasPosService
from ewoa.tests.informes_coherencia.assertions import assert_montos_equivalentes


def _req_tirilla(bodega, **params):
    q = QueryDict(mutable=True)
    q["bodega"] = str(bodega.id)
    for k, v in params.items():
        if v is not None:
            q[k] = str(v)
    return type("Req", (), {"query_params": q})()


@pytest.mark.django_db
@pytest.mark.unit
def test_resumen_pos_e_informe_ventas_mismo_total_dia(escenario_pos_dia_cerrado):
    esc = escenario_pos_dia_cerrado
    user = esc["user"]
    fecha = esc["fecha"]
    bodega_id = esc["bodega"].id

    resumen = ResumenVentasPosService.obtener_resumen(user, fecha, bodega_id)
    ventas_netas = resumen["data"]["ventas_netas"]["total"]

    informe = InformeVentasPosService.generar(
        user,
        InformeVentasPosParams(
            fecha_desde=fecha,
            fecha_hasta=fecha,
            informe_por="producto",
            bodega_id=bodega_id,
            sin_iva=False,
        ),
    )
    total_informe = informe["data"]["totales"]["total_valor"]

    assert_montos_equivalentes(
        ventas_netas,
        total_informe,
        etiqueta="resumen ventas_netas vs informe ventas",
    )
    assert_montos_equivalentes(
        ventas_netas,
        float(esc["monto_neto"]),
        etiqueta="escenario fixture",
    )


@pytest.mark.django_db
@pytest.mark.unit
def test_resumen_pos_y_tirilla_cierre_misma_venta_neta(escenario_pos_dia_cerrado):
    esc = escenario_pos_dia_cerrado
    user = esc["user"]
    fecha = esc["fecha"]
    bodega = esc["bodega"]

    resumen = ResumenVentasPosService.obtener_resumen(user, fecha, bodega.id)
    ventas_resumen = resumen["data"]["ventas_netas"]["total"]

    req = _req_tirilla(
        bodega,
        fecha_inicial=fecha.isoformat(),
        fecha_final=fecha.isoformat(),
        tipos_doc=str(esc["tipo_fv"].id),
    )
    tirilla = InformeTirillaCierreService.datos_desde_peticion(user, req)
    rf = tirilla["tirillas"][0]["resumen_facturacion"]

    assert_montos_equivalentes(
        ventas_resumen,
        rf["total_ventas"],
        etiqueta="resumen vs tirilla total_ventas",
    )
    assert_montos_equivalentes(
        resumen["data"]["notas_credito"]["total"],
        rf["total_notas_credito"],
        etiqueta="notas crédito",
    )


@pytest.mark.django_db
@pytest.mark.unit
def test_tirilla_cierre_cuadre_coincide_resumen_facturacion(escenario_pos_dia_cerrado):
    esc = escenario_pos_dia_cerrado
    user = esc["user"]
    fecha = esc["fecha"]
    bodega = esc["bodega"]

    req = _req_tirilla(
        bodega,
        fecha_inicial=fecha.isoformat(),
        fecha_final=fecha.isoformat(),
        tipos_doc=str(esc["tipo_fv"].id),
    )
    data = InformeTirillaCierreService.datos_desde_peticion(user, req)
    t0 = data["tirillas"][0]
    rf = t0["resumen_facturacion"]
    cuadre = t0["cuadre"]["totales_cuadre"]

    assert_montos_equivalentes(
        rf["total_ventas"],
        cuadre["total_facturacion"] - cuadre["total_notas_credito"],
        etiqueta="total_ventas vs cuadre neto facturación",
    )


@pytest.mark.django_db
@pytest.mark.unit
def test_resumen_pos_pdf_contexto_conserva_payload(escenario_pos_dia_cerrado):
    esc = escenario_pos_dia_cerrado
    user = esc["user"]
    payload = ResumenVentasPosService.obtener_resumen(
        user, esc["fecha"], esc["bodega"].id
    )["data"]
    req = type("R", (), {"user": user})()
    ctx = ResumenVentasPosService._contexto_pdf(req, payload)
    assert ctx["payload"]["ventas_netas"]["total"] == payload["ventas_netas"]["total"]


@pytest.mark.django_db
@pytest.mark.unit
def test_informe_ventas_producto_y_grupo_mismo_total(escenario_pos_dia_cerrado):
    esc = escenario_pos_dia_cerrado
    user = esc["user"]
    base = dict(
        fecha_desde=esc["fecha"],
        fecha_hasta=esc["fecha"],
        bodega_id=esc["bodega"].id,
        sin_iva=False,
    )
    p_prod = InformeVentasPosParams(informe_por="producto", **base)
    p_grupo = InformeVentasPosParams(informe_por="grupo", **base)
    t_prod = InformeVentasPosService.generar(user, p_prod)["data"]["totales"][
        "total_valor"
    ]
    t_grupo = InformeVentasPosService.generar(user, p_grupo)["data"]["totales"][
        "total_valor"
    ]
    assert_montos_equivalentes(t_prod, t_grupo, etiqueta="producto vs grupo")


@pytest.mark.django_db
@pytest.mark.unit
def test_informe_ventas_sin_iva_vs_con_iva(escenario_pos_dia_cerrado):
    esc = escenario_pos_dia_cerrado
    user = esc["user"]
    base = dict(
        fecha_desde=esc["fecha"],
        fecha_hasta=esc["fecha"],
        informe_por="producto",
        bodega_id=esc["bodega"].id,
    )
    con_iva = InformeVentasPosService.generar(
        user, InformeVentasPosParams(**base, sin_iva=False)
    )["data"]["totales"]["total_valor"]
    sin_iva = InformeVentasPosService.generar(
        user, InformeVentasPosParams(**base, sin_iva=True)
    )["data"]["totales"]["total_valor"]
    assert_montos_equivalentes(con_iva, float(esc["monto_neto"]))
    assert_montos_equivalentes(
        con_iva,
        ResumenVentasPosService.obtener_resumen(user, esc["fecha"], esc["bodega"].id)[
            "data"
        ]["ventas_netas"]["total"],
        etiqueta="con IVA vs resumen netas",
    )
    assert sin_iva != con_iva


@pytest.mark.django_db
@pytest.mark.unit
def test_resumen_pos_con_nc_cuadra_tirilla(escenario_pos_fv_y_nc):
    esc = escenario_pos_fv_y_nc
    user = esc["user"]
    resumen = ResumenVentasPosService.obtener_resumen(
        user, esc["fecha"], esc["bodega"].id
    )
    netas = resumen["data"]["ventas_netas"]["total"]
    fac = resumen["data"]["facturacion"]["facturacion_neta"]
    nc = resumen["data"]["notas_credito"]["total"]
    assert_montos_equivalentes(
        netas, float(fac) - float(nc), etiqueta="netas = FV − NC"
    )

    req = _req_tirilla(
        esc["bodega"],
        fecha_inicial=esc["fecha"].isoformat(),
        fecha_final=esc["fecha"].isoformat(),
        tipos_doc=str(esc["tipo_fv"].id),
    )
    rf = InformeTirillaCierreService.datos_desde_peticion(user, req)["tirillas"][0][
        "resumen_facturacion"
    ]
    assert_montos_equivalentes(netas, rf["total_ventas"])
    assert_montos_equivalentes(netas, float(esc["monto_neto"]))
