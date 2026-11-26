"""Pruebas — consulta de cuentas concepto información exógena DIAN (tenant ERP)."""

import pytest

from ewoa.contabilidad.tests.factories_dian_exogena import (
    DianExogenaCuentaContableFactory,
)
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/informacion-exogena/cuenta/"


def _error_code(response):
    return response.data["errors"][0]["code"]


@pytest.mark.django_db
def test_listar_cuentas_retorna_200(api_client, admin):
    DianExogenaCuentaContableFactory(modo_calculo_valor="DC")
    api_client.force_authenticate(user=admin)

    response = api_client.get(URL)

    assert response.status_code == 200
    assert response.data["message"] == "Cuentas Concepto Exógena"
    assert len(response.data["data"]) >= 1
    item = response.data["data"][0]
    for campo in (
        "id",
        "concepto",
        "concepto_desc",
        "cuenta_contable",
        "cuenta_contable_cod",
        "cuenta_contable_desc",
        "columna_destino",
        "modo_calculo_valor",
    ):
        assert campo in item


@pytest.mark.django_db
def test_listar_cuentas_vacio_retorna_lista_vacia(api_client, admin):
    api_client.force_authenticate(user=admin)

    response = api_client.get(URL)

    assert response.status_code == 200
    assert response.data["message"] == "Cuentas Concepto Exógena"
    assert response.data["data"] == []


@pytest.mark.django_db
def test_obtener_cuenta_retorna_200(api_client, admin):
    registro = DianExogenaCuentaContableFactory(
        modo_calculo_valor="D",
        columna_destino="N",
    )
    api_client.force_authenticate(user=admin)

    response = api_client.get(f"{URL}{registro.id}/")

    assert response.status_code == 200
    assert response.data["message"] == "Cuenta Concepto Exógena"
    data = response.data["data"]
    assert data["id"] == registro.id
    assert data["concepto"] == registro.concepto_id
    assert data["modo_calculo_valor"] == "D"
    assert data["columna_destino"] == "N"


@pytest.mark.django_db
def test_consulta_sin_permiso_exocue_001(api_client):
    DianExogenaCuentaContableFactory()
    user = UserFactory()
    api_client.force_authenticate(user=user)

    response = api_client.get(URL)

    assert response.status_code == 403
    assert _error_code(response) == "EXOCUE_001"


@pytest.mark.django_db
def test_obtener_inexistente_exocue_003(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(f"{URL}999999/")
    assert response.status_code == 404
    assert _error_code(response) == "EXOCUE_003"
