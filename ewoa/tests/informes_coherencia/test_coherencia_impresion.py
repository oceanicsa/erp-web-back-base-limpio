"""Carta vs tirilla PDF: mismos totales en contexto de impresión."""

from __future__ import annotations

from decimal import Decimal

import pytest

from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.tests.factories import DocumentoFactory, DocumentoItemFactory
from ewoa.tests.informes_coherencia.assertions import assert_montos_equivalentes
from ewoa.tests.informes_coherencia.conftest import request_con_formato

CAMPOS_NUMERICOS = (
    "total_cantidad_items",
    "total_valor_items",
)


@pytest.mark.django_db
@pytest.mark.unit
def test_impresion_carta_y_tirilla_mismos_totales_numericos():
    documento = DocumentoFactory(
        tot_gran_total=Decimal("35700"),
        tot_valor_iva=Decimal("5700"),
    )
    DocumentoItemFactory(
        documento=documento,
        cantidad=Decimal("3"),
        precio_unitario=Decimal("10000"),
        tot_base=Decimal("30000"),
        tot_valor_iva=Decimal("5700"),
        tot_gran_total=Decimal("35700"),
        numero_item=1,
    )

    ctx_carta = DocumentoImpresionService._preparar_contexto(
        documento, request_con_formato("carta")
    )
    ctx_tirilla = DocumentoImpresionService._preparar_contexto(
        documento, request_con_formato("tirilla_pdf")
    )

    for campo in CAMPOS_NUMERICOS:
        assert_montos_equivalentes(
            ctx_carta[campo],
            ctx_tirilla[campo],
            etiqueta=campo,
        )

    gran_carta = ctx_carta["documento_totales_fmt"]["tot_gran_total"]
    gran_tirilla = ctx_tirilla["documento_totales_fmt"]["tot_gran_total"]
    assert gran_carta == gran_tirilla == "35.700,00"


@pytest.mark.django_db
@pytest.mark.unit
def test_impresion_precuenta_y_tirilla_mismos_totales_items():
    documento = DocumentoFactory(tot_gran_total=Decimal("12000"))
    DocumentoItemFactory(
        documento=documento,
        cantidad=Decimal("4"),
        tot_gran_total=Decimal("12000"),
        numero_item=1,
    )
    ctx_pre = DocumentoImpresionService._preparar_contexto(
        documento, request_con_formato("precuenta_pdf")
    )
    ctx_tir = DocumentoImpresionService._preparar_contexto(
        documento, request_con_formato("tirilla_pdf")
    )
    for campo in CAMPOS_NUMERICOS:
        assert_montos_equivalentes(
            ctx_pre[campo], ctx_tir[campo], etiqueta=f"precuenta/tirilla {campo}"
        )


@pytest.mark.django_db
@pytest.mark.unit
def test_impresion_totales_fmt_coinciden_con_modelo():
    documento = DocumentoFactory(
        tot_gran_total=Decimal("10000"),
        tot_valor_iva=Decimal("1900"),
        tot_descuento=Decimal("500"),
    )
    DocumentoItemFactory(
        documento=documento, tot_gran_total=Decimal("10000"), numero_item=1
    )
    ctx = DocumentoImpresionService._preparar_contexto(
        documento, request_con_formato("carta")
    )
    fmt = ctx["documento_totales_fmt"]
    assert fmt["tot_gran_total"] == "10.000,00"
    assert_montos_equivalentes(
        documento.tot_gran_total,
        ctx["total_valor_items"],
        etiqueta="items vs cabecera sin bolsas",
    )
