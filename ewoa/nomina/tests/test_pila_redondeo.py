"""Redondeo PILA, Decreto 1990 de 2016."""

from decimal import Decimal

from ewoa.nomina.services.pila.redondeo import (
    calcular_aporte,
    redondear_aporte,
    redondear_ibc,
)

SMMLV = Decimal("1423500")


def test_ibc_entero_se_conserva():
    assert redondear_ibc(Decimal("1500000"), 0, SMMLV) == Decimal("1500000")


def test_ibc_sube_al_peso_siguiente():
    assert redondear_ibc(Decimal("1500000.01"), 0, SMMLV) == Decimal("1500001")


def test_ibc_no_baja_del_smmlv_prorrateado():
    piso_quincena = redondear_ibc(Decimal("100"), 15, SMMLV)
    assert piso_quincena == Decimal("711750")
    assert redondear_ibc(Decimal("100"), 30, SMMLV) == SMMLV


def test_ibc_puede_quedar_bajo_el_minimo_si_se_permite():
    assert redondear_ibc(
        Decimal("100"), 30, SMMLV, permitir_inferior=True
    ) == Decimal("100")


def test_aporte_multiplo_de_cien_se_conserva():
    assert redondear_aporte(Decimal("200")) == Decimal("200")
    assert redondear_aporte(Decimal("0")) == Decimal("0")


def test_aporte_sube_al_multiplo_de_cien():
    assert redondear_aporte(Decimal("100.50")) == Decimal("200")
    assert redondear_aporte(Decimal("150")) == Decimal("200")
    assert redondear_aporte(Decimal("1.10")) == Decimal("100")


def test_aporte_no_baja_del_minimo_del_ibc():
    aporte = calcular_aporte(
        Decimal("1000"),
        Decimal("0.16"),
        30,
        SMMLV,
    )
    piso = calcular_aporte(SMMLV, Decimal("0.16"), 0, SMMLV, permitir_inferior=True)
    assert aporte == piso
    assert aporte >= Decimal("227800")
