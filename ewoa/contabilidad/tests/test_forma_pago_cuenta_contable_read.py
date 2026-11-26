import pytest

from ewoa.contabilidad.tests.factories import FormaPagoCuentaContableFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/forma-pago-cuenta-contable/"


@pytest.mark.django_db
def test_retrieve_ok(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = FormaPagoCuentaContableFactory()
    response = api_client.get(f"{URL}{registro.id}/")
    assert response.status_code == 200
    assert response.data["message"] == "Detalle de la configuración de forma de pago"
    assert response.data["data"]["id"] == registro.id
    assert response.data["data"]["forma_pago"] == registro.forma_pago_id


@pytest.mark.django_db
def test_retrieve_no_encontrado(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(f"{URL}999999/")
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "FPPUC_003"


@pytest.mark.django_db
def test_retrieve_sin_permiso(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    registro = FormaPagoCuentaContableFactory()
    response = api_client.get(f"{URL}{registro.id}/")
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "FPPUC_001"
