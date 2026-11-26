import pytest

from ewoa.contabilidad.models.cuenta_base_retencion import CuentaBaseRetencion
from ewoa.contabilidad.tests.factories import CuentaBaseRetencionFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/cuenta-base/"


def _error_code(response):
    return response.data["errors"][0]["code"]


@pytest.mark.django_db
def test_delete_sin_permiso_ctabase_001(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    registro = CuentaBaseRetencionFactory()

    response = api_client.delete(f"{URL}{registro.id}/")

    assert response.status_code == 403
    assert _error_code(response) == "CTABASE_001"
    assert CuentaBaseRetencion.objects.filter(pk=registro.pk).exists()


@pytest.mark.django_db
def test_delete_no_existente_ctabase_003(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.delete(f"{URL}999999/")
    assert response.status_code == 404
    assert _error_code(response) == "CTABASE_003"


@pytest.mark.django_db
def test_delete_ok_elimina_registro(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = CuentaBaseRetencionFactory()
    registro_id = registro.id

    response = api_client.delete(f"{URL}{registro_id}/")

    assert response.status_code == 200
    assert response.data["message"] == "Cuenta con base eliminado exitosamente"
    assert not CuentaBaseRetencion.objects.filter(pk=registro_id).exists()
