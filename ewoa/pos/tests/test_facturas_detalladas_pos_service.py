from __future__ import annotations

from datetime import date

import pytest
from django.http import QueryDict

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import TipoDocumentoFactory
from ewoa.pos.services.facturas_detalladas_pos_service import (
    FacturasDetalladasPosService,
)


@pytest.fixture
def tipos_fv_ids(db):
    tipos = [
        TipoDocumentoFactory(clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA)
        for _ in range(3)
    ]
    return [t.id for t in tipos]


@pytest.mark.django_db
def test_params_desde_query_parsea_ok_con_alias_y_listas(tipos_fv_ids):
    t1, t2, t3 = tipos_fv_ids
    qp = QueryDict(
        f"fecha_desde=2026-04-01"
        f"&fecha_hasta=2026-04-03"
        f"&bodega_id=5"
        f"&tipos_doc={t1},{t2}&tipos_doc={t2},{t3}"
        f"&formas_pago=10&formas_pago=11,12"
        f"&facturas_sin_pagar=true"
    )

    p = FacturasDetalladasPosService.params_desde_query(qp)

    assert p.fecha_inicial == date(2026, 4, 1)
    assert p.fecha_final == date(2026, 4, 3)
    assert p.bodega_id == 5
    assert p.tipos_doc == (t1, t2, t3)
    assert p.formas_pago == (10, 11, 12)
    assert p.facturas_sin_pagar is True
    assert p.documentos_sin_enviar_dian is False
    assert p.mesa_asignada is None


@pytest.mark.django_db
def test_params_desde_query_parsea_documentos_sin_enviar_dian(tipos_fv_ids):
    t1 = tipos_fv_ids[0]
    qp = QueryDict(
        f"fecha_desde=2026-04-01"
        f"&fecha_hasta=2026-04-03"
        f"&bodega_id=5"
        f"&tipos_doc={t1}"
        f"&documentos_sin_enviar_dian=true"
    )

    p = FacturasDetalladasPosService.params_desde_query(qp)

    assert p.documentos_sin_enviar_dian is True


@pytest.mark.django_db
def test_params_desde_query_parsea_mesa_asignada(tipos_fv_ids):
    t1 = tipos_fv_ids[0]
    qp = QueryDict(
        f"fecha_desde=2026-04-01&fecha_hasta=2026-04-03&bodega=5&tipos_doc={t1}"
        f"&mesa_asignada=false"
    )
    p = FacturasDetalladasPosService.params_desde_query(qp)
    assert p.mesa_asignada is False

    qp2 = QueryDict(
        f"fecha_desde=2026-04-01&fecha_hasta=2026-04-03&bodega=5&tipos_doc={t1}"
        f"&mesa_asignada=true"
    )
    p2 = FacturasDetalladasPosService.params_desde_query(qp2)
    assert p2.mesa_asignada is True


@pytest.mark.unit
@pytest.mark.django_db
def test_params_desde_query_tipos_doc_opcional_sin_param():
    qp = QueryDict("fecha_inicial=2026-04-01&fecha_final=2026-04-03&bodega=5")

    p = FacturasDetalladasPosService.params_desde_query(qp)

    assert p.tipos_doc is None


@pytest.mark.unit
def test_params_desde_query_falla_si_rango_invalido():
    qp = QueryDict(
        "fecha_inicial=2026-04-05&fecha_final=2026-04-03&bodega=5&tipos_doc=1"
    )

    with pytest.raises(
        ValueError,
        match="El valor de fecha final no puede ser anterior a fecha inicial",
    ):
        FacturasDetalladasPosService.params_desde_query(qp)


@pytest.mark.django_db
def test_params_desde_query_con_busqueda_no_exige_fechas(tipos_fv_ids):
    t1 = tipos_fv_ids[0]
    qp = QueryDict(f"bodega=5&tipos_doc={t1}&busqueda=125")

    p = FacturasDetalladasPosService.params_desde_query(qp)

    assert p.busqueda == "125"
    assert p.fecha_inicial is None
    assert p.fecha_final is None
    assert p.formas_pago == ()
    assert p.facturas_sin_pagar is False


@pytest.mark.django_db
def test_params_desde_query_con_busqueda_ignora_forma_pago_y_sin_pagar(tipos_fv_ids):
    t1 = tipos_fv_ids[0]
    qp = QueryDict(
        f"bodega=5&tipos_doc={t1}&busqueda=cliente"
        f"&formas_pago=10&facturas_sin_pagar=true&pago_en_linea=true"
    )

    p = FacturasDetalladasPosService.params_desde_query(qp)

    assert p.busqueda == "cliente"
    assert p.formas_pago == ()
    assert p.facturas_sin_pagar is False
    assert p.pago_en_linea is False


@pytest.mark.django_db
def test_params_desde_query_pago_en_linea(tipos_fv_ids):
    t1 = tipos_fv_ids[0]
    qp = QueryDict(
        f"fecha_desde=2026-04-01&fecha_hasta=2026-04-03"
        f"&bodega_id=5&tipos_doc={t1}&pago_en_linea=true"
    )

    p = FacturasDetalladasPosService.params_desde_query(qp)

    assert p.pago_en_linea is True
