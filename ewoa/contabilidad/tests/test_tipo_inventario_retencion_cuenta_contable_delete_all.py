import pytest

from ewoa.contabilidad.models.tipo_inventario_retencion_cuenta_contable import (
    TipoInventarioRetencionCuentaContable,
)
from ewoa.contabilidad.tests.factories import (
    TipoInventarioRetencionCuentaContableFactory,
)
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/tipo-inventario-retencion-cuenta-contable/"


def _error_code(response):
    return response.data["errors"][0]["code"]


@pytest.mark.django_db
def test_delete_all_sin_permiso(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    TipoInventarioRetencionCuentaContableFactory.create_batch(2)
    response = api_client.post(f"{URL}delete-all/")
    assert response.status_code == 403
    assert _error_code(response) == "TINVRETE_001"


@pytest.mark.django_db
def test_delete_all_elimina_todos(api_client, admin):
    api_client.force_authenticate(user=admin)
    TipoInventarioRetencionCuentaContableFactory.create_batch(2)
    response = api_client.post(f"{URL}delete-all/")
    assert response.status_code == 200
    assert (
        response.data["message"]
        == "Grupos de producto - Retenciones - Cuentas Contables eliminadas exitosamente"
    )
    assert TipoInventarioRetencionCuentaContable.objects.count() == 0


@pytest.mark.django_db
def test_delete_all_sin_registros_retorna_cero(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(f"{URL}delete-all/")
    assert response.status_code == 200
    assert response.data["data"]["eliminados"] == 0
    assert response.data["data"]["no_eliminados"] == 0
