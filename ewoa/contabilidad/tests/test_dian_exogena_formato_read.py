"""Pruebas — consulta de formatos información exógena DIAN (tenant ERP)."""

import pytest

from ewoa.contabilidad.tests.factories_dian_exogena import DianExogenaFormatoFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/informacion-exogena/formato/"


@pytest.mark.django_db
def test_listar_formatos_retorna_200(api_client, admin):
    DianExogenaFormatoFactory(formato=2276, descripcion="Formato prueba")
    api_client.force_authenticate(user=admin)

    response = api_client.get(URL)

    assert response.status_code == 200
    assert response.data["message"] == "Formatos de información exógena"
    assert len(response.data["data"]) >= 1
    assert "cuantia_minina_pesos" in response.data["data"][0]


@pytest.mark.django_db
def test_obtener_formato_retorna_200(api_client, admin):
    registro = DianExogenaFormatoFactory(formato=2277, descripcion="Formato detalle")
    api_client.force_authenticate(user=admin)

    response = api_client.get(f"{URL}{registro.id}/")

    assert response.status_code == 200
    assert response.data["message"] == "Formato de información exógena"
    assert response.data["data"]["id"] == registro.id
    assert response.data["data"]["formato"] == 2277


@pytest.mark.django_db
def test_consulta_sin_permiso_exofto_001(api_client):
    DianExogenaFormatoFactory()
    user = UserFactory()
    api_client.force_authenticate(user=user)

    response = api_client.get(URL)

    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "EXOFTO_001"


@pytest.mark.django_db
def test_obtener_inexistente_exofto_003(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(f"{URL}999999/")
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "EXOFTO_003"
