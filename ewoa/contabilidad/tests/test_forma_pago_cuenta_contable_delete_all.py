import pytest

from ewoa.contabilidad.errors import FormaPagoCuentaContablePermissionError
from ewoa.contabilidad.models.forma_pago_cuenta_contable import FormaPagoCuentaContable
from ewoa.contabilidad.services.forma_pago_cuenta_contable_service import (
    FormaPagoCuentaContableService,
)
from ewoa.contabilidad.tests.factories import FormaPagoCuentaContableFactory
from ewoa.users.tests.factories import UserFactory

URL_DELETE_ALL = "/api/contabilidad/forma-pago-cuenta-contable/delete-all/"


@pytest.mark.django_db
def test_delete_all_elimina_todos(api_client, admin):
    api_client.force_authenticate(user=admin)
    FormaPagoCuentaContableFactory()
    FormaPagoCuentaContableFactory(clase_documento=2)
    FormaPagoCuentaContableFactory(clase_documento=3)

    response = api_client.post(URL_DELETE_ALL, {}, format="json")

    assert response.status_code == 200
    assert (
        response.data["message"]
        == "Las configuraciones de formas de pago se eliminaron correctamente"
    )
    assert response.data["data"]["eliminados"] == 3
    assert response.data["data"]["no_eliminados"] == 0
    assert FormaPagoCuentaContable.objects.count() == 0


@pytest.mark.django_db
def test_delete_all_sin_registros_retorna_cero(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL_DELETE_ALL, {}, format="json")
    assert response.status_code == 200
    assert response.data["data"]["eliminados"] == 0
    assert response.data["data"]["no_eliminados"] == 0


@pytest.mark.django_db
def test_delete_all_sin_permiso_servicio():
    user = UserFactory()
    FormaPagoCuentaContableFactory()
    with pytest.raises(FormaPagoCuentaContablePermissionError) as exc:
        FormaPagoCuentaContableService.eliminar_todos(user=user)
    assert exc.value.detail["errors"][0]["code"] == "FPPUC_001"


@pytest.mark.django_db
def test_delete_all_conserva_en_uso(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.forma_pago_cuenta_contable_service."
        "FormaPagoCuentaContableService._registro_en_uso",
        lambda registro: registro.clase_documento == 1,
    )
    api_client.force_authenticate(user=admin)
    en_uso = FormaPagoCuentaContableFactory(clase_documento=1)
    FormaPagoCuentaContableFactory(clase_documento=2)
    response = api_client.post(URL_DELETE_ALL, {}, format="json")
    assert response.status_code == 200
    assert response.data["data"]["eliminados"] == 1
    assert response.data["data"]["no_eliminados"] == 1
    assert FormaPagoCuentaContable.objects.filter(pk=en_uso.pk).exists()
    assert FormaPagoCuentaContable.objects.count() == 1


@pytest.mark.django_db
def test_delete_all_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    FormaPagoCuentaContableFactory()
    response = api_client.post(URL_DELETE_ALL, {}, format="json")
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "FPPUC_001"
    assert FormaPagoCuentaContable.objects.count() == 1
