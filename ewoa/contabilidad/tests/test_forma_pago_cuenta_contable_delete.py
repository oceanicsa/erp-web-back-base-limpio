import pytest

from ewoa.audit.models import LogEntry
from ewoa.contabilidad.errors import (
    FormaPagoCuentaContableEnUsoError,
    FormaPagoCuentaContablePermissionError,
)
from ewoa.contabilidad.models.forma_pago_cuenta_contable import FormaPagoCuentaContable
from ewoa.contabilidad.services.forma_pago_cuenta_contable_service import (
    FormaPagoCuentaContableService,
)
from ewoa.contabilidad.tests.factories import FormaPagoCuentaContableFactory
from ewoa.users.tests.factories import AdminFactory, UserFactory

URL = "/api/contabilidad/forma-pago-cuenta-contable/"


@pytest.mark.django_db
def test_delete_ok(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = FormaPagoCuentaContableFactory()
    registro_id = registro.id
    response = api_client.delete(f"{URL}{registro_id}/")
    assert response.status_code == 200
    assert (
        response.data["message"]
        == "La configuración de forma de pago se eliminó correctamente"
    )
    assert response.data["data"]["id"] == registro_id
    assert not FormaPagoCuentaContable.objects.filter(pk=registro_id).exists()


@pytest.mark.django_db
@pytest.mark.auditlog
def test_delete_genera_log_auditoria(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = FormaPagoCuentaContableFactory()
    before = LogEntry.objects.get_for_model(FormaPagoCuentaContable).count()
    response = api_client.delete(f"{URL}{registro.id}/")
    assert response.status_code == 200
    after = LogEntry.objects.get_for_model(FormaPagoCuentaContable).count()
    assert after == before + 1


@pytest.mark.django_db
def test_delete_no_encontrado(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.delete(f"{URL}999999/")
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "FPPUC_003"


@pytest.mark.django_db
def test_delete_sin_permiso_servicio():
    user = UserFactory()
    registro = FormaPagoCuentaContableFactory()
    with pytest.raises(FormaPagoCuentaContablePermissionError) as exc:
        FormaPagoCuentaContableService.eliminar(user=user, registro=registro)
    assert exc.value.detail["errors"][0]["code"] == "FPPUC_001"
    assert FormaPagoCuentaContable.objects.filter(pk=registro.pk).exists()


@pytest.mark.django_db
def test_delete_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    registro = FormaPagoCuentaContableFactory()
    response = api_client.delete(f"{URL}{registro.id}/")
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "FPPUC_001"
    assert FormaPagoCuentaContable.objects.filter(pk=registro.pk).exists()


@pytest.mark.django_db
def test_delete_rechaza_si_esta_en_uso(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.forma_pago_cuenta_contable_service."
        "FormaPagoCuentaContableService._registro_en_uso",
        lambda _registro: True,
    )
    api_client.force_authenticate(user=admin)
    registro = FormaPagoCuentaContableFactory()
    response = api_client.delete(f"{URL}{registro.id}/")
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "FPPUC_005"
    assert FormaPagoCuentaContable.objects.filter(pk=registro.pk).exists()


@pytest.mark.django_db
def test_delete_en_uso_servicio(monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.forma_pago_cuenta_contable_service."
        "FormaPagoCuentaContableService._registro_en_uso",
        lambda _registro: True,
    )
    admin = AdminFactory()
    registro = FormaPagoCuentaContableFactory()
    with pytest.raises(FormaPagoCuentaContableEnUsoError) as exc:
        FormaPagoCuentaContableService.eliminar(user=admin, registro=registro)
    assert exc.value.detail["errors"][0]["code"] == "FPPUC_005"
    assert FormaPagoCuentaContable.objects.filter(pk=registro.pk).exists()
