"""
Propina en precuenta: sugerida vs cobrada.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ewoa.inventory.models.documentos import EstadoPagoChoices
from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices
from ewoa.inventory.tests.factories import (
    DocumentoFactory,
    DocumentoItemFactory,
    DocumentoPagoFactory,
)
from ewoa.pos.utils.propina_precuenta import (
    base_propina_precuenta,
    calcular_propina_precuenta,
    resolver_propina_precuenta,
    total_item_precuenta,
)

pytestmark = pytest.mark.django_db

_IMPUESTO_INCLUIDO = (
    "ewoa.pos.utils.propina_precuenta.ConfiguracionGeneral."
    "empresa_impuesto_incluido_en_precio"
)


def test_resolver_propina_sugerida_sin_pagos(monkeypatch):
    doc = DocumentoFactory(
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
        tot_gran_total=Decimal("100000"),
    )
    monkeypatch.setattr(
        "ewoa.pos.utils.propina_precuenta.calcular_propina_precuenta",
        lambda *_a, **_k: {
            "porcentaje": 11,
            "valor": Decimal("11000"),
            "base": Decimal("100000"),
        },
    )
    info = resolver_propina_precuenta(doc)
    assert info["es_sugerida"] is True
    assert info["valor"] == Decimal("11000")


def test_resolver_propina_cero_si_ya_pago_sin_propina(monkeypatch):
    doc = DocumentoFactory(
        estado_pago=EstadoPagoChoices.PAGADO,
        tot_gran_total=Decimal("100000"),
    )
    DocumentoPagoFactory(
        documento=doc,
        valor_pago=Decimal("100000"),
        valor_propina=Decimal("0"),
    )
    monkeypatch.setattr(
        "ewoa.pos.utils.propina_precuenta.calcular_propina_precuenta",
        lambda *_a, **_k: {
            "porcentaje": 11,
            "valor": Decimal("11000"),
            "base": Decimal("100000"),
        },
    )
    info = resolver_propina_precuenta(doc)
    assert info["es_sugerida"] is False
    assert info["valor"] == Decimal("0")
    assert info["porcentaje"] == 0


def test_resolver_propina_cobrada_si_ya_pago_con_propina():
    doc = DocumentoFactory(
        estado_pago=EstadoPagoChoices.PAGADO,
        tot_gran_total=Decimal("100000"),
    )
    DocumentoPagoFactory(
        documento=doc,
        valor_pago=Decimal("100000"),
        valor_propina=Decimal("5000"),
    )
    info = resolver_propina_precuenta(doc)
    assert info["es_sugerida"] is False
    assert info["valor"] == Decimal("5000")


def _doc_con_cab_req_propina(cab_req: str):
    doc = DocumentoFactory(tot_gran_total=Decimal("50000"))
    DocumentoItemFactory(
        documento=doc,
        cantidad=Decimal("1"),
        precio_unitario=Decimal("50000"),
        tot_gran_total=Decimal("50000"),
    )
    tipo = doc.tipo_de_documento
    tipo.cab_req_propina = cab_req
    tipo.save(update_fields=["cab_req_propina"])
    return doc


def _config_propina_10(monkeypatch):
    monkeypatch.setattr(
        "ewoa.pos.utils.propina_precuenta.ConfiguracionGeneral.get_int",
        lambda key, default=10: 10 if key == "pos_propina_porcentaje" else default,
    )


def test_calcular_propina_precuenta_cero_si_cab_req_no(monkeypatch):
    doc = _doc_con_cab_req_propina(CabReqTipoDocumentoChoices.NO)
    _config_propina_10(monkeypatch)
    info = calcular_propina_precuenta(doc)
    assert info["porcentaje"] == 0
    assert info["valor"] == Decimal("0")


def test_calcular_propina_precuenta_con_cab_req_opcional(monkeypatch):
    doc = _doc_con_cab_req_propina(CabReqTipoDocumentoChoices.SI_OPCIONAL)
    _config_propina_10(monkeypatch)
    info = calcular_propina_precuenta(doc)
    assert info["porcentaje"] == 10
    assert info["valor"] == Decimal("5000")


def test_calcular_propina_precuenta_cero_si_config_cero(monkeypatch):
    doc = DocumentoFactory(tot_gran_total=Decimal("50000"))
    monkeypatch.setattr(
        "ewoa.pos.utils.propina_precuenta.ConfiguracionGeneral.get_int",
        lambda key, default=10: 0 if key == "pos_propina_porcentaje" else default,
    )
    info = calcular_propina_precuenta(doc)
    assert info["valor"] == Decimal("0")


def test_construir_precuenta_propina_context_activo(monkeypatch):
    from ewoa.pos.utils.propina_precuenta import construir_precuenta_propina_context

    doc = DocumentoFactory(
        tot_gran_total=Decimal("100000"),
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
    )
    DocumentoItemFactory(
        documento=doc,
        cantidad=Decimal("1"),
        precio_unitario=Decimal("100000"),
        tot_gran_total=Decimal("100000"),
    )
    tipo = doc.tipo_de_documento
    tipo.cab_req_propina = CabReqTipoDocumentoChoices.SI_OPCIONAL
    tipo.save(update_fields=["cab_req_propina"])
    monkeypatch.setattr(
        "ewoa.pos.utils.propina_precuenta.ConfiguracionGeneral.get_int",
        lambda key, default=10: 10 if key == "pos_propina_porcentaje" else default,
    )
    monkeypatch.setattr(
        _IMPUESTO_INCLUIDO,
        staticmethod(lambda: True),
    )
    ctx = construir_precuenta_propina_context(doc)
    assert ctx["activo"] is True
    assert ctx["valor_fmt"] is not None
    assert ctx["total_con_propina_fmt"] is not None
    assert "Propina sugerida" in ctx["etiqueta_propina"]
    assert "Ley 1935 de 2018" in ctx["texto_ley_propina"]


def test_total_item_precuenta_no_duplica_descuento_cupon_porcentaje():
    from types import SimpleNamespace

    item = SimpleNamespace(
        tot_gran_total=Decimal("47500"),
        cantidad=Decimal("1"),
        precio_unitario=Decimal("50000"),
        descuento_porcentaje=Decimal("5"),
        descuento_valor=Decimal("2100.84"),
    )
    assert total_item_precuenta(item, impuestos_incluidos_en_precio=True) == Decimal(
        "47500"
    )

    item_sin_tot_gran = SimpleNamespace(
        tot_gran_total=None,
        cantidad=Decimal("1"),
        precio_unitario=Decimal("50000"),
        descuento_porcentaje=Decimal("5"),
        descuento_valor=Decimal("2100.84"),
    )
    assert total_item_precuenta(
        item_sin_tot_gran, impuestos_incluidos_en_precio=True
    ) == Decimal("47500")


def test_base_propina_impuesto_incluido_suma_items_no_flete(monkeypatch):
    monkeypatch.setattr(
        _IMPUESTO_INCLUIDO,
        lambda: True,
    )
    doc = DocumentoFactory(
        tot_gran_total=Decimal("115000"),
        valor_flete=Decimal("15000"),
    )
    DocumentoItemFactory(
        documento=doc,
        cantidad=Decimal("1"),
        precio_unitario=Decimal("100000"),
        tot_gran_total=Decimal("100000"),
    )
    assert base_propina_precuenta(doc) == Decimal("100000")
