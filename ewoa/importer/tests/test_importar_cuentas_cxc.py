"""Pruebas del importador de bancos/cuentas CxC-CxP."""

import pytest
from django.core.exceptions import ObjectDoesNotExist, ValidationError

from ewoa.cxc.models import BancoCaja, CuentaBancariaCaja
from ewoa.importer.models.cxc import (
    ImportarCxcBancoCaja,
    ImportarCxcCuentaBancariaCaja,
    _parsear_numeros_cuenta,
)
from ewoa.importer.validacion_importacion import (
    validar_campos_obligatorios_cuenta_bancaria,
)

pytestmark = pytest.mark.django_db


@pytest.mark.unit
def test_parsear_varios_numeros_cuenta():
    assert _parsear_numeros_cuenta("111, 222;333|444/555") == [
        "111",
        "222",
        "333",
        "444",
        "555",
    ]
    assert _parsear_numeros_cuenta("111, 111, 222") == ["111", "222"]


@pytest.mark.unit
def test_importar_banco_crea_por_descripcion():
    staging = ImportarCxcBancoCaja(descripcion="Bancolombia")
    staging.add_or_create(save_import_instance=False)
    banco = BancoCaja.objects.get(descripcion="Bancolombia")
    assert banco.activo is True


@pytest.mark.unit
def test_importar_banco_duplicado_falla():
    BancoCaja.objects.create(descripcion="Davivienda", activo=True)
    staging = ImportarCxcBancoCaja(descripcion="Davivienda")
    with pytest.raises(ImportarCxcBancoCaja.FoundExistingInstance):
        staging.add_or_create(save_import_instance=False)


@pytest.mark.unit
def test_importar_cuenta_crea_banco_si_no_existe():
    staging = ImportarCxcCuentaBancariaCaja(
        banco_caja_descripcion="Nequi",
        numero_cuenta="1234567890",
    )
    staging.add_or_create(save_import_instance=False)

    banco = BancoCaja.objects.get(descripcion="Nequi")
    cuenta = CuentaBancariaCaja.objects.get(
        banco_caja=banco, numero_cuenta="1234567890"
    )
    assert cuenta.activo is True


@pytest.mark.unit
def test_importar_varios_numeros_en_misma_fila():
    staging = ImportarCxcCuentaBancariaCaja(
        banco_caja_descripcion="Bancolombia",
        numero_cuenta="111, 222; 333",
    )
    staging.add_or_create(save_import_instance=False)

    banco = BancoCaja.objects.get(descripcion="Bancolombia")
    numeros = set(
        CuentaBancariaCaja.objects.filter(banco_caja=banco).values_list(
            "numero_cuenta", flat=True
        )
    )
    assert numeros == {"111", "222", "333"}
    assert all(c.activo for c in CuentaBancariaCaja.objects.filter(banco_caja=banco))


@pytest.mark.unit
def test_importar_varios_crea_solo_los_nuevos():
    banco = BancoCaja.objects.create(descripcion="BBVA", activo=True)
    CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="111", activo=True
    )
    staging = ImportarCxcCuentaBancariaCaja(
        banco_caja_descripcion="BBVA",
        numero_cuenta="111, 222",
    )
    staging.add_or_create(save_import_instance=False)
    assert CuentaBancariaCaja.objects.filter(banco_caja=banco).count() == 2
    assert CuentaBancariaCaja.objects.filter(
        banco_caja=banco, numero_cuenta="222"
    ).exists()


@pytest.mark.unit
def test_importar_cuenta_usa_banco_existente():
    banco = BancoCaja.objects.create(descripcion="BBVA", activo=True)
    staging = ImportarCxcCuentaBancariaCaja(
        banco_caja_descripcion="bbva",
        numero_cuenta="9988",
    )
    staging.add_or_create(save_import_instance=False)

    assert BancoCaja.objects.filter(descripcion__iexact="bbva").count() == 1
    assert CuentaBancariaCaja.objects.filter(
        banco_caja=banco, numero_cuenta="9988"
    ).exists()


@pytest.mark.unit
def test_importar_cuenta_duplicada_falla():
    banco = BancoCaja.objects.create(descripcion="Occidente", activo=True)
    CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="111", activo=True
    )
    staging = ImportarCxcCuentaBancariaCaja(
        banco_caja_descripcion="Occidente",
        numero_cuenta="111",
    )
    with pytest.raises(ImportarCxcCuentaBancariaCaja.FoundExistingInstance):
        staging.add_or_create(save_import_instance=False)


@pytest.mark.unit
def test_load_instance_cuenta_sin_banco_no_existe():
    staging = ImportarCxcCuentaBancariaCaja(
        banco_caja_descripcion="Inexistente",
        numero_cuenta="1",
    )
    with pytest.raises(ObjectDoesNotExist):
        staging.load_instance()


@pytest.mark.unit
def test_numero_cuenta_vacio_falla():
    staging = ImportarCxcCuentaBancariaCaja(
        banco_caja_descripcion="X",
        numero_cuenta="  ,  ; ",
    )
    with pytest.raises(ValidationError):
        staging.add_or_create(save_import_instance=False)


@pytest.mark.unit
def test_validacion_obligatorios_cuenta_bancaria():
    errores = validar_campos_obligatorios_cuenta_bancaria(
        {"banco_caja_descripcion": "", "numero_cuenta": ""}
    )
    assert len(errores) == 2
