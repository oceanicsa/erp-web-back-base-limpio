import pytest

from ewoa.audit.models import LogEntry
from ewoa.contabilidad.models.cuenta_bancaria_caja_cuenta_contable import (
    CuentaBancariaCajaCuentaContable,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory
from ewoa.cxc.models import BancoCaja, CuentaBancariaCaja
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/cuenta-bancaria-caja-cuenta-contable/"


def _payload(**overrides):
    data = {
        "cuenta_bancaria_caja": None,
        "cuenta_contable": None,
    }
    data.update(overrides)
    return data


def _error_code(response):
    return response.data["errors"][0]["code"]


def _crear_cuenta_bancaria(numero_cuenta: str = "1234567890") -> CuentaBancariaCaja:
    banco = BancoCaja.objects.create(descripcion="Banco prueba", activo=True)
    return CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta=numero_cuenta,
        activo=True,
    )


@pytest.mark.django_db
def test_create_ok(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta_bancaria = _crear_cuenta_bancaria()
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="111005",
        descripcion="Bancos",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    before = CuentaBancariaCajaCuentaContable.objects.count()

    response = api_client.post(
        URL,
        _payload(
            cuenta_bancaria_caja=cuenta_bancaria.id,
            cuenta_contable=cuenta.id,
        ),
        format="json",
    )

    assert response.status_code == 201
    assert (
        response.data["message"]
        == "La cuenta contable se asoció correctamente a la cuenta bancaria / caja"
    )
    data = response.data["data"]
    assert data["cuenta_bancaria_caja"] == cuenta_bancaria.id
    assert data["numero_cuenta"] == "1234567890"
    assert data["banco_caja_desc"] == "Banco prueba"
    assert data["cuenta_contable"] == cuenta.id
    assert data["cuenta_contable_cuenta"] == "111005"
    assert CuentaBancariaCajaCuentaContable.objects.count() == before + 1


@pytest.mark.django_db
@pytest.mark.auditlog
def test_create_genera_log_auditoria(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta_bancaria = _crear_cuenta_bancaria("9876543210")
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    before = LogEntry.objects.get_for_model(CuentaBancariaCajaCuentaContable).count()
    response = api_client.post(
        URL,
        _payload(
            cuenta_bancaria_caja=cuenta_bancaria.id,
            cuenta_contable=cuenta.id,
        ),
        format="json",
    )
    assert response.status_code == 201
    after = LogEntry.objects.get_for_model(CuentaBancariaCajaCuentaContable).count()
    assert after == before + 1


@pytest.mark.parametrize(
    "campo",
    ["cuenta_bancaria_caja", "cuenta_contable"],
)
@pytest.mark.django_db
def test_create_rechaza_campo_requerido(api_client, admin, campo):
    api_client.force_authenticate(user=admin)
    cuenta_bancaria = _crear_cuenta_bancaria("111")
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    payload = _payload(
        cuenta_bancaria_caja=cuenta_bancaria.id,
        cuenta_contable=cuenta.id,
    )
    del payload[campo]
    response = api_client.post(URL, payload, format="json")
    assert response.status_code == 400
    assert _error_code(response) == "CBCCU_004"
    assert response.data["errors"][0]["field"] == campo


@pytest.mark.django_db
def test_create_rechaza_cuenta_bancaria_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.post(
        URL,
        _payload(cuenta_bancaria_caja=999999, cuenta_contable=cuenta.id),
        format="json",
    )
    assert response.status_code == 404
    assert _error_code(response) == "CBCCU_007"


@pytest.mark.django_db
def test_create_rechaza_cuenta_bancaria_inactiva(api_client, admin):
    api_client.force_authenticate(user=admin)
    banco = BancoCaja.objects.create(descripcion="Banco inactivo", activo=True)
    cuenta_bancaria = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="0001",
        activo=False,
    )
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.post(
        URL,
        _payload(
            cuenta_bancaria_caja=cuenta_bancaria.id,
            cuenta_contable=cuenta.id,
        ),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "CBCCU_008"


@pytest.mark.django_db
def test_create_rechaza_cuenta_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta_bancaria = _crear_cuenta_bancaria("222")
    response = api_client.post(
        URL,
        _payload(cuenta_bancaria_caja=cuenta_bancaria.id, cuenta_contable=999999),
        format="json",
    )
    assert response.status_code == 404
    assert _error_code(response) == "PUC_003"


@pytest.mark.django_db
def test_create_rechaza_cuenta_inactiva(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta_bancaria = _crear_cuenta_bancaria("333")
    cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=False,
    )
    response = api_client.post(
        URL,
        _payload(
            cuenta_bancaria_caja=cuenta_bancaria.id,
            cuenta_contable=cuenta.id,
        ),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "PUC_007"


@pytest.mark.django_db
def test_create_rechaza_cuenta_mayor(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta_bancaria = _crear_cuenta_bancaria("444")
    cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        activo=True,
    )
    response = api_client.post(
        URL,
        _payload(
            cuenta_bancaria_caja=cuenta_bancaria.id,
            cuenta_contable=cuenta.id,
        ),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "PUC_020"


@pytest.mark.django_db
def test_create_rechaza_duplicado(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta_bancaria = _crear_cuenta_bancaria("555")
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    payload = _payload(
        cuenta_bancaria_caja=cuenta_bancaria.id,
        cuenta_contable=cuenta.id,
    )
    assert api_client.post(URL, payload, format="json").status_code == 201
    response = api_client.post(URL, payload, format="json")
    assert response.status_code == 400
    assert _error_code(response) == "CBCCU_002"


@pytest.mark.django_db
def test_create_sin_permiso(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    cuenta_bancaria = _crear_cuenta_bancaria("666")
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.post(
        URL,
        _payload(
            cuenta_bancaria_caja=cuenta_bancaria.id,
            cuenta_contable=cuenta.id,
        ),
        format="json",
    )
    assert response.status_code == 403
    assert _error_code(response) == "CBCCU_001"


@pytest.mark.django_db
def test_list_ok(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(URL)
    assert response.status_code == 200
    assert (
        response.data["message"]
        == "Listado de cuentas contables por cuenta bancaria / caja"
    )
    assert isinstance(response.data["data"], list)
