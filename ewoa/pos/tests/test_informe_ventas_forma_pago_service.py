"""Pruebas del servicio de informe ventas por forma de pago (agrupación sin I/O)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from ewoa.pos.services.informe_ventas_forma_pago_servicio import (
    InformeVentasFormaPagoServicio,
    MovimientoInforme,
)
from ewoa.pos.services.parametros_venta_forma_pago import (
    MODO_BODEGA_FORMA_TIPO,
    VentaFormaPagoParametros,
)


def _mov(**kwargs) -> MovimientoInforme:
    base = dict(
        fecha=date(2026, 4, 1),
        creado_en=None,
        tipo_codigo="FV",
        clase_documento=1,
        prefijo_numero="01-1",
        ref_documental="REF",
        tercero_txt="-",
        tercero_id=None,
        forma_pago_id=1,
        forma_pago_etiqueta="EF-EFECTIVO",
        usuario_txt="u",
        valor=Decimal("10"),
        observaciones="",
        bodega_id=1,
        doc_id=1,
        orden_numero=1,
        valor_iva=Decimal("1"),
        valor_inc=Decimal("0"),
        valor_desc=Decimal("0"),
        es_recibo_ingreso=False,
        es_recibo_egreso=False,
        es_nota_credito=False,
    )
    base.update(kwargs)
    return MovimientoInforme(**base)


@pytest.fixture
def parametros_min() -> VentaFormaPagoParametros:
    return VentaFormaPagoParametros(
        fecha_inicial=date(2026, 4, 1),
        fecha_final=date(2026, 4, 30),
        bodega_ids=(1,),
        modo=MODO_BODEGA_FORMA_TIPO,
        incluir_nc=False,
        incluir_recibos_pos=False,
        formas_pago=frozenset(),
        tercero_id=None,
        aplica_filtro_hora=False,
        hora_inicial_aplicada=None,
        hora_final_aplicada=None,
    )


@pytest.mark.unit
def test_armar_modo_bodega_forma_tipo_agrupa_primero_por_forma(
    parametros_min: VentaFormaPagoParametros,
):
    """
    En modo bodega/forma/tipo, el PDF debe listar primero forma de pago y
    dentro los tipos de documento (bloques por tipo).
    """
    movs = [
        _mov(
            forma_pago_id=2,
            forma_pago_etiqueta="TD-TARJETA",
            tipo_codigo="FV",
            valor=Decimal("200"),
            valor_iva=Decimal("20"),
            doc_id=10,
            orden_numero=3,
        ),
        _mov(
            forma_pago_id=1,
            forma_pago_etiqueta="EF-EFECTIVO",
            tipo_codigo="NC",
            valor=Decimal("50"),
            valor_iva=Decimal("5"),
            doc_id=20,
            orden_numero=2,
        ),
        _mov(
            forma_pago_id=1,
            forma_pago_etiqueta="EF-EFECTIVO",
            tipo_codigo="FV",
            valor=Decimal("100"),
            valor_iva=Decimal("10"),
            doc_id=30,
            orden_numero=1,
        ),
    ]
    svc = InformeVentasFormaPagoServicio(parametros_min)
    cuerpo, _ = svc._armar_modo_bodega_forma_tipo(movs, "Bodega prueba")

    assert "formas" in cuerpo
    formas = cuerpo["formas"]
    etiquetas = [f["forma_etiqueta"] for f in formas]
    assert etiquetas == ["EF-EFECTIVO", "TD-TARJETA"]

    ef = formas[0]
    tipos_en_ef = [b["tipo_codigo"] for b in ef["bloques_tipo"]]
    assert tipos_en_ef == ["FV", "NC"]

    suma_ef = sum((b["sub_total"] for b in ef["bloques_tipo"]), Decimal("0"))
    assert suma_ef == Decimal("150")
