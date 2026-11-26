"""Impresión compras/entradas: carta vs tirilla y totales ítem ↔ contexto."""

from __future__ import annotations

from decimal import Decimal

import pytest

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_documento import NaturalezaChoices
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.tests.factories import (
    DocumentoFactory,
    DocumentoItemFactory,
    TipoDocumentoFactory,
)
from ewoa.tests.informes_coherencia.assertions import assert_montos_equivalentes
from ewoa.tests.informes_coherencia.conftest import request_con_formato


@pytest.mark.django_db
@pytest.mark.unit
def test_entrada_carta_y_tirilla_mismos_totales_items():
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
        naturaleza=NaturalezaChoices.ENTRADA,
        es_documento_electronico=False,
    )
    documento = DocumentoFactory(
        tipo_de_documento=tipo,
        tot_gran_total=Decimal("80"),
    )
    DocumentoItemFactory(
        documento=documento,
        numero_item=1,
        cantidad=Decimal("4"),
        costo_unitario=Decimal("20"),
        tot_gran_total=Decimal("80"),
        precio_unitario=Decimal("999"),
    )

    ctx_c = DocumentoImpresionService._preparar_contexto(
        documento, request_con_formato("carta")
    )
    ctx_t = DocumentoImpresionService._preparar_contexto(
        documento, request_con_formato("tirilla_pdf")
    )

    assert ctx_c["items"][0]["precio_unitario"] == Decimal("20")
    assert_montos_equivalentes(ctx_c["total_valor_items"], ctx_t["total_valor_items"])
    assert_montos_equivalentes(ctx_c["total_valor_items"], Decimal("80"))
    assert ctx_c["etiqueta_valor_unitario"] == ctx_t["etiqueta_valor_unitario"]


@pytest.mark.django_db
@pytest.mark.unit
def test_factura_compra_totales_fmt_igual_en_carta_y_tirilla():
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        naturaleza=NaturalezaChoices.ENTRADA,
        es_documento_electronico=False,
    )
    documento = DocumentoFactory(
        tipo_de_documento=tipo,
        tot_gran_total=Decimal("119000"),
        tot_valor_iva=Decimal("19000"),
    )
    DocumentoItemFactory(
        documento=documento,
        tot_gran_total=Decimal("119000"),
        tot_base=Decimal("100000"),
        numero_item=1,
    )

    ctx_c = DocumentoImpresionService._preparar_contexto(
        documento, request_con_formato("carta")
    )
    ctx_t = DocumentoImpresionService._preparar_contexto(
        documento, request_con_formato("tirilla_pdf")
    )

    assert (
        ctx_c["documento_totales_fmt"]["tot_gran_total"]
        == ctx_t["documento_totales_fmt"]["tot_gran_total"]
    )
    assert_montos_equivalentes(
        documento.tot_gran_total,
        ctx_c["total_valor_items"],
        tol=Decimal("0.02"),
    )
    assert ctx_c["etiqueta_valor_unitario"] == "Precio Unitario sin IVA"
