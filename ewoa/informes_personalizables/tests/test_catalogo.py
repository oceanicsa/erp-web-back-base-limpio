import pytest

from ewoa.informes_personalizables.catalogo import TABLAS_BASE
from ewoa.users.tests.factories import AdminFactory

pytestmark = pytest.mark.django_db

URL = "/api/informes-personalizables/catalogo/"


def _auth(api_client, user):
    api_client.force_authenticate(user)
    return api_client


def test_catalogo_lista_cinco_tablas(api_client):
    user = AdminFactory()
    _auth(api_client, user)
    response = api_client.get(URL)
    assert response.status_code == 200
    tablas = response.data["data"]["tablas"]
    keys = [t["key"] for t in tablas]
    assert tuple(keys) == TABLAS_BASE
    for tabla in tablas:
        assert tabla["campos"]
        assert "orm" not in tabla["campos"][0]
