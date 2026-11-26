"""Pruebas de copia de saldos de inventario al abrir períodos (sin mes 13)."""

from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.services.periodo_services import PeriodoService
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.inventory.models.documentos import SaldoProducto
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    ProductoFactory,
    SaldoProductoFactory,
)

User = get_user_model()

pytestmark = pytest.mark.django_db


def _user_con_permisos():
    user = User.objects.create_user(
        username="saldo_inv_user",
        email="saldo_inv@test.com",
        password="testpass",
    )
    user.is_superuser = True
    user.save()
    return user


class TestSaldoInventarioAperturaPeriodo:
    def test_apertura_mes_intermedio_copia_desde_anterior(self):
        """Mes posterior a 1 y menor a 12: copia saldos del mes anterior."""
        user = _user_con_permisos()
        PeriodoFactory(anio=2024, mes=3, estado=EstadoPeriodoChoices.ABIERTO)
        bodega = BodegaFactory(maneja_existencias=True, activo=True)
        producto = ProductoFactory(maneja_existencias=True, activo=True)
        SaldoProductoFactory(
            anio=2024,
            mes=3,
            bodega=bodega,
            producto=producto,
            saldo_total=Decimal("15"),
            costo_total=Decimal("150"),
        )

        PeriodoService.abrir_periodo(user, {})

        saldo = SaldoProducto.objects.get(
            anio=2024, mes=4, bodega=bodega, producto=producto
        )
        assert saldo.saldo_total == Decimal("15")

    def test_apertura_diciembre_no_crea_saldos_mes_13(self):
        """Al abrir diciembre no existen saldos de producto en mes 13."""
        user = _user_con_permisos()
        for mes in range(1, 12):
            PeriodoFactory(anio=2024, mes=mes, estado=EstadoPeriodoChoices.ABIERTO)
        bodega = BodegaFactory(maneja_existencias=True, activo=True)
        producto = ProductoFactory(maneja_existencias=True, activo=True)
        SaldoProductoFactory(
            anio=2024,
            mes=11,
            bodega=bodega,
            producto=producto,
            saldo_total=Decimal("8"),
            costo_total=Decimal("80"),
        )

        PeriodoService.abrir_periodo(user, {})

        assert SaldoProducto.objects.filter(anio=2024, mes=13).count() == 0
        assert SaldoProducto.objects.filter(anio=2024, mes=12, bodega=bodega).exists()

    def test_apertura_enero_copia_desde_diciembre_anio_anterior(self):
        """Al abrir enero, los saldos vienen de diciembre del año anterior (no mes 13)."""
        user = _user_con_permisos()
        for mes in range(1, 13):
            PeriodoFactory(anio=2024, mes=mes, estado=EstadoPeriodoChoices.ABIERTO)
        PeriodoFactory(anio=2024, mes=13, estado=EstadoPeriodoChoices.ABIERTO)
        bodega = BodegaFactory(maneja_existencias=True, activo=True)
        producto = ProductoFactory(maneja_existencias=True, activo=True)
        SaldoProductoFactory(
            anio=2024,
            mes=12,
            bodega=bodega,
            producto=producto,
            saldo_total=Decimal("22"),
            costo_total=Decimal("220"),
        )
        SaldoProductoFactory(
            anio=2024,
            mes=13,
            bodega=bodega,
            producto=producto,
            saldo_total=Decimal("999"),
            costo_total=Decimal("9990"),
        )

        PeriodoService.abrir_periodo(user, {})

        saldo = SaldoProducto.objects.get(
            anio=2025, mes=1, bodega=bodega, producto=producto
        )
        assert saldo.saldo_total == Decimal("22")
        assert not SaldoProducto.objects.filter(anio=2025, mes=13).exists()

    def test_no_copia_saldo_producto_totalmente_en_cero(self):
        """Saldo con cantidad y costo en cero no se arrastra al mes siguiente."""
        user = _user_con_permisos()
        PeriodoFactory(anio=2024, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        bodega = BodegaFactory(maneja_existencias=True, activo=True)
        producto = ProductoFactory(maneja_existencias=True, activo=True)
        SaldoProductoFactory(
            anio=2024,
            mes=4,
            bodega=bodega,
            producto=producto,
            saldo_total=Decimal("0"),
            costo_total=Decimal("0"),
        )

        PeriodoService.abrir_periodo(user, {})

        assert not SaldoProducto.objects.filter(
            anio=2024, mes=5, bodega=bodega, producto=producto
        ).exists()

    def test_apertura_idempotente_si_saldo_destino_ya_existe(self):
        """Si el trigger ya creó el saldo del mes nuevo, abrir período no falla."""
        user = _user_con_permisos()
        PeriodoFactory(anio=2024, mes=7, estado=EstadoPeriodoChoices.ABIERTO)
        bodega = BodegaFactory(maneja_existencias=True, activo=True)
        producto = ProductoFactory(maneja_existencias=True, activo=True)
        SaldoProductoFactory(
            anio=2024,
            mes=7,
            bodega=bodega,
            producto=producto,
            saldo_total=Decimal("10"),
            costo_total=Decimal("100"),
        )
        # Saldo ya presente en el mes destino (p. ej. por movimiento / trigger).
        SaldoProductoFactory(
            anio=2024,
            mes=8,
            bodega=bodega,
            producto=producto,
            saldo_total=Decimal("12"),
            costo_total=Decimal("120"),
        )

        result = PeriodoService.abrir_periodo(user, {})

        assert result["data"]["mes"] == 8
        saldo = SaldoProducto.objects.get(
            anio=2024, mes=8, bodega=bodega, producto=producto
        )
        # Conserva el saldo ya existente (no lo pisa con la copia).
        assert saldo.saldo_total == Decimal("12")
        assert (
            SaldoProducto.objects.filter(
                anio=2024, mes=8, bodega=bodega, producto=producto
            ).count()
            == 1
        )
