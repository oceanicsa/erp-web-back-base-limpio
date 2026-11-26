"""
Entrada recibos — payload alineado a ReciboCxcService.
"""

from datetime import date
from decimal import Decimal

import pytest

from ewoa.common.tests.factories import TerceroFactory
from ewoa.cxc.models.banco_caja import BancoCaja, CuentaBancariaCaja
from ewoa.cxc.models.documento_saldo import DocumentoCxc
from ewoa.inventory.tests.factories import DocumentoFactory
from ewoa.integraciones.services.integracion_entrada_recibo_payload import (
    normalizar_payload_recibo_entrada,
)

pytestmark = pytest.mark.django_db


def test_normaliza_cuentas_legacy_alias():
    tercero = TerceroFactory()
    banco = BancoCaja.objects.create(descripcion="Banco test", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="999888777",
        activo=True,
    )
    out = normalizar_payload_recibo_entrada(
        {
            "tipo_documento": "recibo",
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "cuentas": [
                {"cuenta_bancaria": cuenta.id, "valor": "100000"},
            ],
        },
        db_alias="default",
    )
    fila = out["valor_cuenta_bancaria"][0]
    assert fila["cuenta_bancaria_caja"] == cuenta.id
    assert fila["valor_recibido"] == "100000"


def test_cuenta_bancaria_por_numero_cuenta_hallazgo_pdf():
    """QA envió numero_cuenta en cuenta_bancaria_caja (ej.

    122313123).
    """
    banco = BancoCaja.objects.create(descripcion="pruebapg", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="122313123",
        activo=True,
    )
    tercero = TerceroFactory()
    out = normalizar_payload_recibo_entrada(
        {
            "tipo_documento": "recibo",
            "fecha": "2026-10-20",
            "tercero": tercero.id,
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": "122313123", "valor_recibido": "120000"},
            ],
        },
        db_alias="default",
    )
    assert out["valor_cuenta_bancaria"][0]["cuenta_bancaria_caja"] == cuenta.id


def test_tercero_por_nit_campo_legacy():
    tercero = TerceroFactory(identificacion="900317001")
    banco = BancoCaja.objects.create(descripcion="B2", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="111",
        activo=True,
    )
    out = normalizar_payload_recibo_entrada(
        {
            "tipo_documento": "recibo",
            "fecha": "2026-04-10",
            "tercero_nit": "900317001",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "1"},
            ],
        },
        db_alias="default",
    )
    assert out["tercero"] == tercero.id


def test_facturas_alias_id_documento_cxc():
    tercero = TerceroFactory()
    documento = DocumentoFactory(
        tercero=tercero,
        numero_documento=77,
        prefijo="FV",
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )
    out = normalizar_payload_recibo_entrada(
        {
            "tipo_documento": "recibo",
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "facturas": [{"factura": doc_cxc.id, "valor_pagado": "50"}],
        },
        db_alias="default",
    )
    assert out["facturas_pagadas"][0]["factura"] == doc_cxc.id


def test_factura_por_numero_documento_sin_id_cxc():
    tercero = TerceroFactory()
    documento = DocumentoFactory(
        tercero=tercero,
        numero_documento=99001,
        prefijo="01",
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("5000"),
        saldo=Decimal("5000"),
    )
    out = normalizar_payload_recibo_entrada(
        {
            "tipo_documento": "recibo",
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "facturas_pagadas": [
                {
                    "factura": 99001,
                    "prefijo": "01",
                    "valor_pagado": "5000",
                }
            ],
        },
        db_alias="default",
    )
    assert out["facturas_pagadas"][0]["factura"] == doc_cxc.id
