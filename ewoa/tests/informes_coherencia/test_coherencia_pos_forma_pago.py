"""POS: informe ventas forma pago vs informe ventas / tirilla cierre."""

from __future__ import annotations

from decimal import Decimal

import pytest
from django.http import QueryDict

from ewoa.pos.services.informe_tirilla_cierre_service import InformeTirillaCierreService
from ewoa.pos.services.informe_ventas_forma_pago_servicio import (
    InformeVentasFormaPagoServicio,
)
from ewoa.pos.services.informe_ventas_pos_service import (
    INFORME_POR_FORMA_PAGO,
    InformeVentasPosParams,
    InformeVentasPosService,
)
from ewoa.pos.services.parametros_venta_forma_pago import MODO_FORMA_PAGO_RESUMIDO
from ewoa.pos.services.resumen_ventas_pos_service import ResumenVentasPosService
from ewoa.tests.informes_coherencia.assertions import assert_montos_equivalentes
from ewoa.tests.informes_coherencia.conftest import parametros_informe_forma_pago


def _req_tirilla(bodega, **params):
    q = QueryDict(mutable=True)
    q["bodega"] = str(bodega.id)
    for k, v in params.items():
        if v is not None:
            q[k] = str(v)
    return type("Req", (), {"query_params": q})()


@pytest.mark.django_db
@pytest.mark.unit
def test_informe_forma_pago_documento_cuadra_con_informe_ventas_pos(
    escenario_pos_dia_cerrado,
):
    esc = escenario_pos_dia_cerrado
    user = esc["user"]
    fecha = esc["fecha"]
    bodega_id = esc["bodega"].id

    params_fp = parametros_informe_forma_pago(
        fecha,
        bodega_id,
        tipos_doc=(esc["tipo_fv"].id,),
    )
    servicio = InformeVentasFormaPagoServicio(params_fp)
    bodegas = servicio._cargar_bodegas_ordenadas()
    movs = servicio._recolectar_movimientos(bodegas)
    total_mov = sum((m.valor for m in movs), Decimal("0"))

    informe = InformeVentasPosService.generar(
        user,
        InformeVentasPosParams(
            fecha_desde=fecha,
            fecha_hasta=fecha,
            informe_por=INFORME_POR_FORMA_PAGO,
            bodega_id=bodega_id,
            sin_iva=False,
            tipos_doc=(esc["tipo_fv"].id,),
        ),
    )
    total_pos = Decimal(str(informe["data"]["totales"]["total_valor"]))

    assert_montos_equivalentes(
        total_mov,
        total_pos,
        etiqueta="movimientos forma pago vs informe POS forma_pago",
    )


@pytest.mark.django_db
@pytest.mark.unit
def test_informe_forma_pago_resumido_y_resumen_pos_misma_facturacion(
    escenario_pos_dia_cerrado,
):
    esc = escenario_pos_dia_cerrado
    user = esc["user"]
    fecha = esc["fecha"]
    bodega_id = esc["bodega"].id

    params = parametros_informe_forma_pago(
        fecha,
        bodega_id,
        modo=MODO_FORMA_PAGO_RESUMIDO,
        tipos_doc=(esc["tipo_fv"].id,),
    )
    servicio = InformeVentasFormaPagoServicio(params)
    movs = servicio._recolectar_movimientos(servicio._cargar_bodegas_ordenadas())
    total_mov = sum((m.valor for m in movs), Decimal("0"))

    resumen = ResumenVentasPosService.obtener_resumen(user, fecha, bodega_id)
    ventas_netas = resumen["data"]["ventas_netas"]["total"]

    assert_montos_equivalentes(total_mov, esc["monto_neto"])
    assert_montos_equivalentes(
        ventas_netas,
        float(esc["monto_neto"]),
        etiqueta="resumen POS ventas netas",
    )


@pytest.mark.django_db
@pytest.mark.unit
def test_tirilla_cierre_facturacion_forma_pago_cuadra_escenario(
    escenario_pos_dia_cerrado,
):
    esc = escenario_pos_dia_cerrado
    user = esc["user"]
    req = _req_tirilla(
        esc["bodega"],
        fecha_inicial=esc["fecha"].isoformat(),
        fecha_final=esc["fecha"].isoformat(),
        tipos_doc=str(esc["tipo_fv"].id),
    )
    data = InformeTirillaCierreService.datos_desde_peticion(user, req)
    t0 = data["tirillas"][0]
    suma_fac = sum(
        (
            Decimal(str(fp["facturacion"]))
            for fp in t0["ventas_por_forma_pago"]["formas"]
        ),
        Decimal("0"),
    )
    assert_montos_equivalentes(
        suma_fac,
        esc["monto_neto"],
        etiqueta="suma facturación por forma vs FV del día",
    )
