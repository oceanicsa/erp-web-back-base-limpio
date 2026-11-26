"""Pruebas — consulta de conceptos información exógena DIAN (tenant ERP)."""

import pytest

from ewoa.contabilidad.tests.factories_dian_exogena import (
    DianExogenaConceptoFactory,
    DianExogenaFormatoFactory,
)
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/informacion-exogena/concepto/"


def _error_code(response):
    return response.data["errors"][0]["code"]


@pytest.mark.django_db
def test_listar_conceptos_retorna_200(api_client, admin):
    formato = DianExogenaFormatoFactory(formato=2276)
    DianExogenaConceptoFactory(
        formato=formato,
        concepto=10,
        descripcion="Pagos y abonos en cuenta",
    )
    api_client.force_authenticate(user=admin)

    response = api_client.get(URL)

    assert response.status_code == 200
    assert response.data["message"] == "Conceptos Formato Exógena"
    assert len(response.data["data"]) >= 1
    item = response.data["data"][0]
    for campo in (
        "id",
        "formato",
        "formato_desc",
        "concepto",
        "descripcion",
        "tercero_presentacion",
        "tercero_presentacion_nit",
        "tercero_presentacion_desc",
        "aplica_cuantia_minima",
        "activo",
        "created_at",
        "updated_at",
    ):
        assert campo in item


@pytest.mark.django_db
def test_obtener_concepto_retorna_200(api_client, admin):
    formato = DianExogenaFormatoFactory(formato=2277)
    registro = DianExogenaConceptoFactory(
        formato=formato,
        concepto=11,
        descripcion="Concepto detalle",
    )
    api_client.force_authenticate(user=admin)

    response = api_client.get(f"{URL}{registro.id}/")

    assert response.status_code == 200
    assert response.data["message"] == "Concepto Exógena"
    data = response.data["data"]
    assert data["id"] == registro.id
    assert data["formato"] == 2277
    assert data["concepto"] == 11


@pytest.mark.django_db
def test_consulta_sin_permiso_exocon_001(api_client):
    DianExogenaConceptoFactory()
    user = UserFactory()
    api_client.force_authenticate(user=user)

    response = api_client.get(URL)

    assert response.status_code == 403
    assert _error_code(response) == "EXOCON_001"


@pytest.mark.django_db
def test_obtener_inexistente_exocon_003(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(f"{URL}999999/")
    assert response.status_code == 404
    assert _error_code(response) == "EXOCON_003"
