import pytest

from ewoa.contabilidad.errors import TipoComprobanteConsecutivoPermissionError
from ewoa.contabilidad.models.tipo_comprobante_consecutivo import (
    TipoComprobanteConsecutivo,
)
from ewoa.contabilidad.services.tipo_comprobante_consecutivo_service import (
    TipoComprobanteConsecutivoService,
)
from ewoa.contabilidad.tests.factories import TipoComprobanteConsecutivoFactory
from ewoa.users.tests.factories import UserFactory

URL_DELETE_ALL = "/api/contabilidad/consecutivos-tipos-comprobantes/delete-all/"


@pytest.mark.django_db
def test_delete_all_elimina_todos(api_client, admin):
    api_client.force_authenticate(user=admin)
    TipoComprobanteConsecutivoFactory(consecutivo=1)
    TipoComprobanteConsecutivoFactory(consecutivo=2)
    TipoComprobanteConsecutivoFactory(consecutivo=3)

    response = api_client.post(URL_DELETE_ALL, {}, format="json")

    assert response.status_code == 200
    assert response.data["message"] == "Consecutivos eliminados exitosamente"
    assert response.data["data"]["eliminados"] == 3
    assert response.data["data"]["no_eliminados"] == 0
    assert TipoComprobanteConsecutivo.objects.count() == 0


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
    TipoComprobanteConsecutivoFactory()
    with pytest.raises(TipoComprobanteConsecutivoPermissionError) as exc:
        TipoComprobanteConsecutivoService.eliminar_todos(user=user)
    assert exc.value.detail["errors"][0]["code"] == "TPCPCON_001"


@pytest.mark.django_db
def test_delete_all_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    TipoComprobanteConsecutivoFactory()
    response = api_client.post(URL_DELETE_ALL, {}, format="json")
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "TPCPCON_001"
    assert TipoComprobanteConsecutivo.objects.count() == 1
