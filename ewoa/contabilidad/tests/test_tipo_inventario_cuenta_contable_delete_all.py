import pytest

from ewoa.contabilidad.errors import TipoInventarioCuentaContablePermissionError
from ewoa.contabilidad.models.tipo_inventario_cuenta_contable import (
    TipoInventarioCuentaContable,
)
from ewoa.contabilidad.services.tipo_inventario_cuenta_contable_service import (
    TipoInventarioCuentaContableService,
)
from ewoa.contabilidad.tests.factories import TipoInventarioCuentaContableFactory
from ewoa.users.tests.factories import UserFactory

URL_DELETE_ALL = "/api/contabilidad/tipo-inventario-cuenta-contable/delete-all/"


@pytest.mark.django_db
def test_delete_all_elimina_todos(api_client, admin):
    api_client.force_authenticate(user=admin)
    TipoInventarioCuentaContableFactory()
    TipoInventarioCuentaContableFactory(clase_documento=4)

    response = api_client.post(URL_DELETE_ALL, {}, format="json")

    assert response.status_code == 200
    assert (
        response.data["message"]
        == "Las configuraciones contables de tipos de inventario se eliminaron correctamente"
    )
    assert response.data["data"]["eliminados"] == 2
    assert response.data["data"]["no_eliminados"] == 0
    assert TipoInventarioCuentaContable.objects.count() == 0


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
    TipoInventarioCuentaContableFactory()
    with pytest.raises(TipoInventarioCuentaContablePermissionError) as exc:
        TipoInventarioCuentaContableService.eliminar_todos(user=user)
    assert exc.value.detail["errors"][0]["code"] == "TINVPUC_001"


@pytest.mark.django_db
def test_delete_all_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    TipoInventarioCuentaContableFactory()
    response = api_client.post(URL_DELETE_ALL, {}, format="json")
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "TINVPUC_001"
    assert TipoInventarioCuentaContable.objects.count() == 1
