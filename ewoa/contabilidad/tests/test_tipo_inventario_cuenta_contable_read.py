import pytest

from ewoa.contabilidad.tests.factories import TipoInventarioCuentaContableFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/tipo-inventario-cuenta-contable/"


@pytest.mark.django_db
def test_retrieve_ok(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = TipoInventarioCuentaContableFactory()
    response = api_client.get(f"{URL}{registro.id}/")
    assert response.status_code == 200
    assert (
        response.data["message"]
        == "Detalle de la configuración contable del tipo de inventario"
    )
    assert response.data["data"]["id"] == registro.id


@pytest.mark.django_db
def test_retrieve_no_encontrado(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(f"{URL}999999/")
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "TINVPUC_003"


@pytest.mark.django_db
def test_list_sin_permiso(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    response = api_client.get(URL)
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "TINVPUC_001"
