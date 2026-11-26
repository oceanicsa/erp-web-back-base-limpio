"""Etiquetas legibles del motor contable (sin IDs internos)."""

from __future__ import annotations

import pytest

from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    etiqueta_cuenta_bancaria_caja,
)
from ewoa.cxc.models.banco_caja import BancoCaja, CuentaBancariaCaja


@pytest.mark.django_db
def test_etiqueta_cuenta_bancaria_caja_banco_y_numero():
    banco = BancoCaja.objects.create(descripcion="Caja principal", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(banco_caja=banco, numero_cuenta="001")

    etiqueta = etiqueta_cuenta_bancaria_caja(cuenta)

    assert etiqueta == '"Caja principal" — número de cuenta 001'
    assert "ID" not in etiqueta


@pytest.mark.django_db
def test_etiqueta_cuenta_bancaria_caja_solo_banco():
    banco = BancoCaja.objects.create(descripcion="Banco Davivienda", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(banco_caja=banco, numero_cuenta="")

    etiqueta = etiqueta_cuenta_bancaria_caja(cuenta)

    assert etiqueta == '"Banco Davivienda"'
    assert "ID" not in etiqueta


@pytest.mark.django_db
def test_etiqueta_cuenta_bancaria_caja_por_id_sin_objeto():
    banco = BancoCaja.objects.create(descripcion="Caja POS", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(banco_caja=banco, numero_cuenta="37")

    etiqueta = etiqueta_cuenta_bancaria_caja(
        cuenta_bancaria_caja_id=cuenta.pk,
    )

    assert etiqueta == '"Caja POS" — número de cuenta 37'
    assert "ID" not in etiqueta


@pytest.mark.django_db
def test_etiqueta_cuenta_bancaria_caja_sin_datos_configurados():
    banco = BancoCaja.objects.create(descripcion="", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(banco_caja=banco, numero_cuenta="")

    etiqueta = etiqueta_cuenta_bancaria_caja(cuenta)

    assert etiqueta == "cuenta bancaria o caja (sin banco ni número configurados)"
    assert "ID" not in etiqueta
