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


def _crear_registro() -> CuentaBancariaCajaCuentaContable:
    banco = BancoCaja.objects.create(descripcion="Caja", activo=True)
    cuenta_bancaria = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="001",
        activo=True,
    )
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="111001",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    return CuentaBancariaCajaCuentaContable.objects.create(
        cuenta_bancaria_caja=cuenta_bancaria,
        cuenta_contable=cuenta,
    )


@pytest.mark.django_db
def test_update_ok_cambia_cuenta(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = _crear_registro()
    nueva_cuenta = PlanDeCuentasFactory(
        cuenta_contable="111010",
        descripcion="Caja",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    response = api_client.put(
        f"{URL}{registro.id}/",
        {"cuenta_contable": nueva_cuenta.id},
        format="json",
    )
    assert response.status_code == 200
    assert response.data["message"] == "La cuenta contable se actualizó correctamente"
    assert response.data["data"]["cuenta_contable"] == nueva_cuenta.id
    assert response.data["data"]["cuenta_contable_cuenta"] == "111010"
    registro.refresh_from_db()
    assert registro.cuenta_contable_id == nueva_cuenta.id


@pytest.mark.django_db
def test_update_sin_cambios_devuelve_registro(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = _crear_registro()
    response = api_client.put(f"{URL}{registro.id}/", {}, format="json")
    assert response.status_code == 200
    assert response.data["data"]["id"] == registro.id
    assert (
        response.data["data"]["cuenta_bancaria_caja"]
        == registro.cuenta_bancaria_caja_id
    )


@pytest.mark.django_db
@pytest.mark.auditlog
def test_update_genera_log_auditoria(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = _crear_registro()
    nueva_cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    before = LogEntry.objects.get_for_model(CuentaBancariaCajaCuentaContable).count()
    response = api_client.put(
        f"{URL}{registro.id}/",
        {"cuenta_contable": nueva_cuenta.id},
        format="json",
    )
    assert response.status_code == 200
    after = LogEntry.objects.get_for_model(CuentaBancariaCajaCuentaContable).count()
    assert after == before + 1


@pytest.mark.django_db
def test_update_sin_permiso(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    registro = _crear_registro()
    nueva_cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    response = api_client.put(
        f"{URL}{registro.id}/",
        {"cuenta_contable": nueva_cuenta.id},
        format="json",
    )
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "CBCCU_001"
