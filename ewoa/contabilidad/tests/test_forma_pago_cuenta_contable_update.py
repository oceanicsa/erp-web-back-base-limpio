import pytest

from ewoa.audit.models import LogEntry
from ewoa.contabilidad.errors import FormaPagoCuentaContablePermissionError
from ewoa.contabilidad.models.forma_pago_cuenta_contable import FormaPagoCuentaContable
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.services.forma_pago_cuenta_contable_service import (
    FormaPagoCuentaContableService,
)
from ewoa.contabilidad.tests.factories import (
    FormaPagoCuentaContableFactory,
    PlanDeCuentasFactory,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import FormaDePagoFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/forma-pago-cuenta-contable/"


@pytest.mark.django_db
def test_update_ok_cambia_cuenta(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = FormaPagoCuentaContableFactory()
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
    registro = FormaPagoCuentaContableFactory()
    response = api_client.put(f"{URL}{registro.id}/", {}, format="json")
    assert response.status_code == 200
    assert response.data["data"]["id"] == registro.id
    assert response.data["data"]["forma_pago"] == registro.forma_pago_id


@pytest.mark.django_db
@pytest.mark.auditlog
def test_update_genera_log_auditoria(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = FormaPagoCuentaContableFactory()
    nueva_cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    before = LogEntry.objects.get_for_model(FormaPagoCuentaContable).count()
    response = api_client.put(
        f"{URL}{registro.id}/",
        {"cuenta_contable": nueva_cuenta.id},
        format="json",
    )
    assert response.status_code == 200
    after = LogEntry.objects.get_for_model(FormaPagoCuentaContable).count()
    assert after == before + 1


@pytest.mark.django_db
def test_update_ignora_forma_pago_y_clase_documento(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = FormaPagoCuentaContableFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    )
    otra_forma = FormaDePagoFactory(activo=True)
    nueva_cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    response = api_client.put(
        f"{URL}{registro.id}/",
        {
            "forma_pago": otra_forma.id,
            "clase_documento": TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            "cuenta_contable": nueva_cuenta.id,
        },
        format="json",
    )
    assert response.status_code == 200
    registro.refresh_from_db()
    assert registro.cuenta_contable_id == nueva_cuenta.id
    assert registro.forma_pago_id != otra_forma.id
    assert registro.clase_documento == TipoDocumentoConstants.CLASE_FACTURA_COMPRA


@pytest.mark.django_db
def test_update_rechaza_cuenta_mayor(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = FormaPagoCuentaContableFactory()
    cuenta_mayor = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        activo=True,
    )
    response = api_client.put(
        f"{URL}{registro.id}/",
        {"cuenta_contable": cuenta_mayor.id},
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_020"


@pytest.mark.django_db
def test_update_id_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.put(
        f"{URL}999999/",
        {"cuenta_contable": cuenta.id},
        format="json",
    )
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "FPPUC_003"


@pytest.mark.django_db
def test_update_sin_permiso_servicio():
    user = UserFactory()
    registro = FormaPagoCuentaContableFactory()
    nueva_cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    with pytest.raises(FormaPagoCuentaContablePermissionError) as exc:
        FormaPagoCuentaContableService.modificar(
            user=user,
            registro_id=registro.id,
            payload={"cuenta_contable": nueva_cuenta.id},
        )
    assert exc.value.detail["errors"][0]["code"] == "FPPUC_001"


@pytest.mark.django_db
def test_update_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    registro = FormaPagoCuentaContableFactory()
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
    assert response.data["errors"][0]["code"] == "FPPUC_001"
    registro.refresh_from_db()
    assert registro.cuenta_contable_id != nueva_cuenta.id
