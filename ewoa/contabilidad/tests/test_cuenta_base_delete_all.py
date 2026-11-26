import pytest

from ewoa.contabilidad.models.cuenta_base_retencion import CuentaBaseRetencion
from ewoa.contabilidad.tests.factories import CuentaBaseRetencionFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/cuenta-base/delete-all/"


@pytest.mark.django_db
def test_delete_all_sin_permiso(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    CuentaBaseRetencionFactory()

    response = api_client.post(URL, {}, format="json")

    assert response.status_code == 403
    assert CuentaBaseRetencion.objects.exists()


@pytest.mark.django_db
def test_delete_all_elimina_registros(api_client, admin):
    api_client.force_authenticate(user=admin)
    CuentaBaseRetencionFactory()
    CuentaBaseRetencionFactory()

    response = api_client.post(URL, {}, format="json")

    assert response.status_code == 200
    assert response.data["message"] == "Cuentas con base eliminadas exitosamente"
    assert response.data["data"]["eliminados"] == 2
    assert response.data["data"]["no_eliminados"] == 0
    assert not CuentaBaseRetencion.objects.exists()


@pytest.mark.django_db
def test_delete_all_sin_registros(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL, {}, format="json")
    assert response.status_code == 200
    assert response.data["data"]["eliminados"] == 0
