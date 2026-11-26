import pytest

from ewoa.contabilidad.models.cuenta_bancaria_caja_cuenta_contable import (
    CuentaBancariaCajaCuentaContable,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory
from ewoa.cxc.models import BancoCaja, CuentaBancariaCaja
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/cuenta-bancaria-caja-cuenta-contable/"


def _crear_registro() -> CuentaBancariaCajaCuentaContable:
    banco = BancoCaja.objects.create(descripcion="Banco", activo=True)
    cuenta_bancaria = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="999",
        activo=True,
    )
    cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    return CuentaBancariaCajaCuentaContable.objects.create(
        cuenta_bancaria_caja=cuenta_bancaria,
        cuenta_contable=cuenta,
    )


@pytest.mark.django_db
def test_delete_ok(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = _crear_registro()
    registro_id = registro.id
    response = api_client.delete(f"{URL}{registro_id}/")
    assert response.status_code == 200
    assert (
        response.data["message"]
        == "La configuración de cuenta bancaria / caja se eliminó correctamente"
    )
    assert not CuentaBancariaCajaCuentaContable.objects.filter(pk=registro_id).exists()


@pytest.mark.django_db
def test_delete_sin_permiso(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    registro = _crear_registro()
    response = api_client.delete(f"{URL}{registro.id}/")
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "CBCCU_001"


@pytest.mark.django_db
def test_delete_no_encontrado(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.delete(f"{URL}999999/")
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "CBCCU_003"
