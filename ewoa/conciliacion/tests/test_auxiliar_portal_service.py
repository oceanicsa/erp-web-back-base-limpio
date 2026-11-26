"""
Tests del auxiliar de conciliación (saldo_inicial + movimientos).

docker compose -f testing.local.yml -p erp-web-back-dev exec -T django \
  pytest ewoa/conciliacion/tests/test_auxiliar_portal_service.py -q --tb=short
"""

from __future__ import annotations

import base64
import json
from decimal import Decimal

import pytest

from ewoa.conciliacion.services.auxiliar_service import consultar_auxiliar_portal
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    DocumentoCtItemFactory,
    PlanDeCuentasFactory,
    SaldoContableFactory,
)


@pytest.mark.django_db
class TestAuxiliarPortalSaldoInicial:
    def test_incluye_saldo_inicial_por_cuenta(self):
        cuenta = PlanDeCuentasFactory(
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_contable="11100503",
            activo=True,
        )
        doc_prev = DocumentoCtFactory(
            anio=2026, mes=5, dia=20, fecha_texto="2026-05-20", anulado=False
        )
        DocumentoCtItemFactory(
            documento=doc_prev,
            numero_item=1,
            cuenta_contable=cuenta,
            valor_movimiento=Decimal("1000000"),
            debito_credito=DebitoCreditoChoices.DEBITO,
        )
        DocumentoCtItemFactory(
            documento=doc_prev,
            numero_item=2,
            cuenta_contable=cuenta,
            valor_movimiento=Decimal("200000"),
            debito_credito=DebitoCreditoChoices.CREDITO,
        )

        doc_rango = DocumentoCtFactory(
            anio=2026, mes=6, dia=10, fecha_texto="2026-06-10", anulado=False
        )
        DocumentoCtItemFactory(
            documento=doc_rango,
            numero_item=1,
            cuenta_contable=cuenta,
            valor_movimiento=Decimal("50000"),
            debito_credito=DebitoCreditoChoices.DEBITO,
        )

        payload = consultar_auxiliar_portal("2026-06-01", "2026-06-30")
        assert "data" in payload
        assert "saldo_inicial" in payload
        assert "saldo_final" in payload

        saldos_ini = {s["cuenta"]: s["saldo"] for s in payload["saldo_inicial"]}
        assert saldos_ini["11100503"] == 800000.0  # 1_000_000 - 200_000

        saldos_fin = {s["cuenta"]: s["saldo"] for s in payload["saldo_final"]}
        assert saldos_fin["11100503"] == 850000.0  # 800_000 + 50_000

        movs = json.loads(base64.b64decode(payload["data"]))
        assert len(movs) == 1
        assert movs[0]["cuenta"] == "11100503"
        assert movs[0]["debito"] == 50000.0

    def test_saldo_inicial_desde_entidad_saldo_contable(self):
        """Parte del saldo_anterior en SaldoContable al inicio del mes."""
        cuenta = PlanDeCuentasFactory(
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_contable="11100504",
            activo=True,
        )
        SaldoContableFactory(
            anio=2026,
            mes=7,
            cuenta_contable=cuenta,
            saldo_anterior=Decimal("1500000"),
            total_debitos=Decimal("0"),
            total_creditos=Decimal("0"),
        )
        doc_rango = DocumentoCtFactory(
            anio=2026, mes=7, dia=5, fecha_texto="2026-07-05", anulado=False
        )
        DocumentoCtItemFactory(
            documento=doc_rango,
            numero_item=1,
            cuenta_contable=cuenta,
            valor_movimiento=Decimal("200000"),
            debito_credito=DebitoCreditoChoices.DEBITO,
        )

        payload = consultar_auxiliar_portal("2026-07-01", "2026-07-31")
        assert "saldo_inicial" in payload
        assert "saldo_final" in payload

        saldos_ini = {s["cuenta"]: s["saldo"] for s in payload["saldo_inicial"]}
        assert saldos_ini["11100504"] == 1500000.0

        saldos_fin = {s["cuenta"]: s["saldo"] for s in payload["saldo_final"]}
        assert saldos_fin["11100504"] == 1700000.0  # 1_500_000 + 200_000

    def test_saldo_inicial_intra_mes_calcula_solo_movimientos_del_mes(self):
        """
        Para fecha_inicial intra-mes, parte de SaldoContable y solo suma/resta
        débitos y créditos del mes hasta fecha_inicial.
        """
        cuenta = PlanDeCuentasFactory(
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_contable="11100505",
            activo=True,
        )
        SaldoContableFactory(
            anio=2026,
            mes=8,
            cuenta_contable=cuenta,
            saldo_anterior=Decimal("2000000"),
            total_debitos=Decimal("0"),
            total_creditos=Decimal("0"),
        )
        # Movimiento intra-mes previo al inicio del rango (2026-08-05 < 2026-08-10)
        doc_intra = DocumentoCtFactory(
            anio=2026, mes=8, dia=5, fecha_texto="2026-08-05", anulado=False
        )
        DocumentoCtItemFactory(
            documento=doc_intra,
            numero_item=1,
            cuenta_contable=cuenta,
            valor_movimiento=Decimal("300000"),
            debito_credito=DebitoCreditoChoices.DEBITO,
        )
        DocumentoCtItemFactory(
            documento=doc_intra,
            numero_item=2,
            cuenta_contable=cuenta,
            valor_movimiento=Decimal("50000"),
            debito_credito=DebitoCreditoChoices.CREDITO,
        )

        # Movimiento dentro del rango (2026-08-12)
        doc_rango = DocumentoCtFactory(
            anio=2026, mes=8, dia=12, fecha_texto="2026-08-12", anulado=False
        )
        DocumentoCtItemFactory(
            documento=doc_rango,
            numero_item=1,
            cuenta_contable=cuenta,
            valor_movimiento=Decimal("100000"),
            debito_credito=DebitoCreditoChoices.CREDITO,
        )

        payload = consultar_auxiliar_portal("2026-08-10", "2026-08-20")
        saldos_ini = {s["cuenta"]: s["saldo"] for s in payload["saldo_inicial"]}
        # saldo_inicial = 2_000_000 (saldo_anterior) + 300_000 (deb) - 50_000 (cred) = 2_250_000
        assert saldos_ini["11100505"] == 2250000.0

        saldos_fin = {s["cuenta"]: s["saldo"] for s in payload["saldo_final"]}
        # saldo_final = 2_250_000 - 100_000 = 2_150_000
        assert saldos_fin["11100505"] == 2150000.0

    def test_rango_sin_movimientos_previos_saldo_cero(self):
        cuenta = PlanDeCuentasFactory(
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_contable="11100999",
            activo=True,
        )
        doc = DocumentoCtFactory(
            anio=2026, mes=6, dia=5, fecha_texto="2026-06-05", anulado=False
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=1,
            cuenta_contable=cuenta,
            valor_movimiento=Decimal("100"),
            debito_credito=DebitoCreditoChoices.DEBITO,
        )

        payload = consultar_auxiliar_portal("2026-06-01", "2026-06-30")
        saldos = {s["cuenta"]: s["saldo"] for s in payload["saldo_inicial"]}
        assert saldos["11100999"] == 0.0

    def test_array_vacio_incluye_saldo_inicial_vacio(self):
        payload = consultar_auxiliar_portal("2099-01-01", "2099-01-31")
        assert json.loads(base64.b64decode(payload["data"])) == []
        assert payload["saldo_inicial"] == []
        assert payload["saldo_final"] == []
