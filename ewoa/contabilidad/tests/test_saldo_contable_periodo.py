"""Pruebas de arrastre de saldos contables al abrir períodos (mes 13)."""

from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.services.periodo_services import PeriodoService
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.models.saldo_contable import SaldoContable
from ewoa.contabilidad.tests.factories import SaldoContableFactory

User = get_user_model()

pytestmark = pytest.mark.django_db


def _user_con_permisos():
    user = User.objects.create_user(
        username="saldo_ct_user",
        email="saldo_ct@test.com",
        password="testpass",
    )
    user.is_superuser = True
    user.save()
    return user


class TestSaldoContableAperturaPeriodo:
    def test_apertura_mes_intermedio_copia_mes_anterior(self):
        """Mes 2-11: saldo_anterior del nuevo = cierre del período anterior."""
        user = _user_con_permisos()
        PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        saldo_prev = SaldoContableFactory(
            anio=2024,
            mes=1,
            saldo_anterior=Decimal("100"),
            total_debitos=Decimal("40"),
            total_creditos=Decimal("15"),
        )

        PeriodoService.abrir_periodo(user, {})

        saldo_nuevo = SaldoContable.objects.get(
            anio=2024,
            mes=2,
            cuenta_contable=saldo_prev.cuenta_contable,
            tercero=saldo_prev.tercero,
            centro_costo=saldo_prev.centro_costo,
        )
        assert saldo_nuevo.saldo_anterior == Decimal("125")

    def test_apertura_diciembre_copia_11_a_12_y_12_a_13(self):
        """Al abrir mes 12 se pasan saldos 11→12 y 12→13."""
        user = _user_con_permisos()
        for mes in range(1, 12):
            PeriodoFactory(anio=2024, mes=mes, estado=EstadoPeriodoChoices.ABIERTO)
        SaldoContableFactory(
            anio=2024,
            mes=11,
            saldo_anterior=Decimal("50"),
            total_debitos=Decimal("20"),
            total_creditos=Decimal("5"),
        )

        PeriodoService.abrir_periodo(user, {})

        cuenta = SaldoContable.objects.filter(anio=2024, mes=11).first().cuenta_contable
        saldo_12 = SaldoContable.objects.get(anio=2024, mes=12, cuenta_contable=cuenta)
        saldo_13 = SaldoContable.objects.get(anio=2024, mes=13, cuenta_contable=cuenta)

        assert saldo_12.saldo_anterior == Decimal("65")
        assert saldo_13.saldo_anterior == saldo_12.saldo_anterior + (
            saldo_12.total_debitos - saldo_12.total_creditos
        )

    def test_apertura_enero_copia_mes_13_anio_anterior(self):
        """Al abrir enero, los saldos vienen del mes 13 del año inmediatamente anterior."""
        user = _user_con_permisos()
        for mes in range(1, 13):
            PeriodoFactory(anio=2024, mes=mes, estado=EstadoPeriodoChoices.ABIERTO)
        PeriodoFactory(anio=2024, mes=13, estado=EstadoPeriodoChoices.ABIERTO)
        saldo_cierre = SaldoContableFactory(
            anio=2024,
            mes=13,
            saldo_anterior=Decimal("200"),
            total_debitos=Decimal("10"),
            total_creditos=Decimal("30"),
        )

        PeriodoService.abrir_periodo(user, {})

        saldo_enero = SaldoContable.objects.get(
            anio=2025,
            mes=1,
            cuenta_contable=saldo_cierre.cuenta_contable,
            tercero=saldo_cierre.tercero,
            centro_costo=saldo_cierre.centro_costo,
        )
        assert saldo_enero.saldo_anterior == Decimal("180")

    def test_no_copia_saldo_contable_con_cierre_cero(self):
        """Si el cierre del período origen es 0, no se crea registro en el nuevo mes."""
        user = _user_con_permisos()
        PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        saldo_prev = SaldoContableFactory(
            anio=2024,
            mes=1,
            saldo_anterior=Decimal("100"),
            total_debitos=Decimal("40"),
            total_creditos=Decimal("140"),
        )

        PeriodoService.abrir_periodo(user, {})

        assert not SaldoContable.objects.filter(
            anio=2024,
            mes=2,
            cuenta_contable=saldo_prev.cuenta_contable,
            tercero=saldo_prev.tercero,
            centro_costo=saldo_prev.centro_costo,
        ).exists()
