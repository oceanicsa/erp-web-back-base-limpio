"""Pruebas — eliminación masiva de cuentas concepto información exógena DIAN (tenant ERP)."""

import pytest

from ewoa.contabilidad.models.dian_exogena import DianExogenaCuentaContable
from ewoa.contabilidad.tests.factories_dian_exogena import (
    DianExogenaCuentaContableFactory,
)
from ewoa.users.tests.factories import UserFactory

URL_DELETE_ALL = "/api/contabilidad/informacion-exogena/cuenta/delete-all/"


def _error_code(response):
    return response.data["errors"][0]["code"]


@pytest.mark.django_db
def test_delete_all_elimina_todos(api_client, admin):
    api_client.force_authenticate(user=admin)
    DianExogenaCuentaContableFactory()
    DianExogenaCuentaContableFactory()

    response = api_client.post(URL_DELETE_ALL, {}, format="json")

    assert response.status_code == 200
    assert (
        response.data["message"] == "Cuentas Concepto exógena eliminadas exitosamente"
    )
    assert response.data["data"]["eliminados"] == 2
    assert response.data["data"]["no_eliminados"] == 0
    assert DianExogenaCuentaContable.objects.count() == 0


@pytest.mark.django_db
def test_delete_all_sin_registros_retorna_cero(api_client, admin):
    api_client.force_authenticate(user=admin)

    response = api_client.post(URL_DELETE_ALL, {}, format="json")

    assert response.status_code == 200
    assert (
        response.data["message"] == "Cuentas Concepto exógena eliminadas exitosamente"
    )
    assert response.data["data"]["eliminados"] == 0
    assert response.data["data"]["no_eliminados"] == 0


@pytest.mark.django_db
def test_delete_all_sin_permiso_exocue_001(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    DianExogenaCuentaContableFactory()

    response = api_client.post(URL_DELETE_ALL, {}, format="json")

    assert response.status_code == 403
    assert _error_code(response) == "EXOCUE_001"
    assert DianExogenaCuentaContable.objects.count() == 1
