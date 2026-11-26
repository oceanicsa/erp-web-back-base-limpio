from __future__ import annotations

from datetime import date

import pytest
from django.http import QueryDict

from ewoa.pos.errors.errores_informe_ventas_forma_pago import (
    InformeVentasFormaPagoValidationError,
)
from ewoa.pos.services.parametros_venta_forma_pago import VentaFormaPagoParametros

pytestmark = pytest.mark.django_db


@pytest.mark.unit
def test_parametros_ventas_forma_pago_modo_es_obligatorio():
    qp = QueryDict("fecha_inicial=2026-04-01&fecha_final=2026-04-07&bodega=5")
    with pytest.raises(InformeVentasFormaPagoValidationError):
        VentaFormaPagoParametros.desde_query(qp)


@pytest.mark.unit
def test_parametros_ventas_forma_pago_modo_invalido():
    qp = QueryDict(
        "fecha_inicial=2026-04-01&fecha_final=2026-04-07&bodega=5&modo=algo-raro"
    )
    with pytest.raises(InformeVentasFormaPagoValidationError):
        VentaFormaPagoParametros.desde_query(qp)


@pytest.mark.unit
def test_parametros_ventas_forma_pago_modo_alias_valido():
    qp = QueryDict(
        "fecha_inicial=2026-04-01&fecha_final=2026-04-07&bodega=5&modo=forma_pago_tipo_doc"
    )
    p = VentaFormaPagoParametros.desde_query(qp)
    assert p.fecha_inicial == date(2026, 4, 1)
    assert p.fecha_final == date(2026, 4, 7)
    assert p.bodega_ids == (5,)
    assert p.bodega_id == 5
    assert p.modo == "forma_pago_tipo_doc"


@pytest.mark.unit
def test_parametros_ventas_forma_pago_modo_formato_antiguo_con_mas():
    # En querystrings ``+`` es espacio; el alias real lleva ``+`` literal entre segmentos.
    qp = QueryDict(mutable=True)
    qp.setlist("fecha_inicial", ["2026-04-01"])
    qp.setlist("fecha_final", ["2026-04-07"])
    qp.setlist("bodega", ["5"])
    qp.setlist("modo", ["forma-pago+tipo-doc"])
    p = VentaFormaPagoParametros.desde_query(qp)
    assert p.modo == "forma_pago_tipo_doc"


@pytest.mark.unit
def test_parametros_ventas_forma_pago_multibodega_comas():
    qp = QueryDict(
        "fecha_inicial=2026-04-01&fecha_final=2026-04-07&bodega=3,1,2&modo=documento"
    )
    p = VentaFormaPagoParametros.desde_query(qp)
    assert p.bodega_ids == (3, 1, 2)
    assert p.bodega_id == 3


@pytest.mark.unit
def test_parametros_ventas_forma_pago_multibodega_getlist():
    qp = QueryDict(
        "fecha_inicial=2026-04-01&fecha_final=2026-04-07&bodega=2&bodega=5&modo=documento"
    )
    p = VentaFormaPagoParametros.desde_query(qp)
    assert p.bodega_ids == (2, 5)


@pytest.mark.unit
def test_parametros_ventas_forma_pago_bodega_token_invalido():
    qp = QueryDict(
        "fecha_inicial=2026-04-01&fecha_final=2026-04-07&bodega=abc&modo=documento"
    )
    with pytest.raises(InformeVentasFormaPagoValidationError) as exc:
        VentaFormaPagoParametros.desde_query(qp)
    assert exc.value.detail["errors"][0]["code"] == "POSIFP_010"
    assert exc.value.detail["errors"][0]["field"] == "bodega"


@pytest.mark.unit
def test_parametros_ventas_forma_pago_bodega_presente_sin_ids_validos():
    qp = QueryDict(
        "fecha_inicial=2026-04-01&fecha_final=2026-04-07&bodega=,," "&modo=documento"
    )
    with pytest.raises(InformeVentasFormaPagoValidationError) as exc:
        VentaFormaPagoParametros.desde_query(qp)
    assert exc.value.detail["errors"][0]["code"] == "POSIFP_011"
    assert exc.value.detail["errors"][0]["field"] == "bodega"


@pytest.mark.unit
def test_parametros_ventas_forma_pago_formas_pago_opcional_ausente():
    qp = QueryDict(
        "fecha_inicial=2026-04-01&fecha_final=2026-04-07&bodega=1&modo=documento"
    )
    p = VentaFormaPagoParametros.desde_query(qp)
    assert p.formas_pago == frozenset()


@pytest.mark.unit
def test_parametros_ventas_forma_pago_formas_pago_lista_valida():
    qp = QueryDict(
        "fecha_inicial=2026-04-01&fecha_final=2026-04-07&bodega=1&modo=documento"
        "&formas_pago=2,3&formas_pago=2"
    )
    p = VentaFormaPagoParametros.desde_query(qp)
    assert p.formas_pago == frozenset({2, 3})


@pytest.mark.unit
def test_parametros_ventas_forma_pago_formas_pago_token_invalido():
    qp = QueryDict(
        "fecha_inicial=2026-04-01&fecha_final=2026-04-07&bodega=1&modo=documento"
        "&formas_pago=xx"
    )
    with pytest.raises(InformeVentasFormaPagoValidationError) as exc:
        VentaFormaPagoParametros.desde_query(qp)
    assert exc.value.detail["errors"][0]["code"] == "POSIFP_010"
    assert exc.value.detail["errors"][0]["field"] == "formas_pago"
