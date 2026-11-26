import pytest

from ewoa.informes_personalizables.models import EstructuraInforme
from ewoa.informes_personalizables.tests.factories import estructura_payload
from ewoa.users.tests.factories import AdminFactory, UserFactory

pytestmark = pytest.mark.django_db

URL = "/api/informes-personalizables/estructuras/"


def _auth(api_client, user):
    api_client.force_authenticate(user)
    return api_client


def test_crear_estructura(api_client):
    user = AdminFactory()
    _auth(api_client, user)
    response = api_client.post(URL, estructura_payload(), format="json")
    assert response.status_code == 201
    assert response.data["data"]["nombre"] == "Terceros activos"
    assert EstructuraInforme.objects.filter(usuario=user).count() == 1


def test_rechaza_campo_invalido(api_client):
    user = AdminFactory()
    _auth(api_client, user)
    payload = estructura_payload(campos=[{"key": "campo_hack", "orden": 0}])
    response = api_client.post(URL, payload, format="json")
    assert response.status_code == 400


def test_listar_solo_propias(api_client):
    owner = AdminFactory()
    other = AdminFactory(username="otro")
    EstructuraInforme.objects.create(
        usuario=other, **estructura_payload(nombre="De otro")
    )
    _auth(api_client, owner)
    api_client.post(URL, estructura_payload(nombre="Mia"), format="json")
    response = api_client.get(URL)
    assert response.status_code == 200
    nombres = [item["nombre"] for item in response.data["data"]]
    assert nombres == ["Mia"]


def test_rechaza_nombre_duplicado(api_client):
    user = AdminFactory()
    _auth(api_client, user)
    assert api_client.post(URL, estructura_payload(), format="json").status_code == 201
    duplicado = api_client.post(URL, estructura_payload(), format="json")
    assert duplicado.status_code == 400


def test_retrieve_estructura_de_otro_usuario_404(api_client):
    owner = AdminFactory()
    otro = AdminFactory(username="otro_admin")
    _auth(api_client, owner)
    created = api_client.post(URL, estructura_payload(), format="json")
    estructura_id = created.data["data"]["id"]
    _auth(api_client, otro)
    response = api_client.get(f"{URL}{estructura_id}/")
    assert response.status_code == 404


def test_eliminar_es_soft_delete(api_client):
    user = AdminFactory()
    _auth(api_client, user)
    created = api_client.post(URL, estructura_payload(), format="json")
    estructura_id = created.data["data"]["id"]
    response = api_client.delete(f"{URL}{estructura_id}/")
    assert response.status_code == 204
    assert EstructuraInforme.objects.get(pk=estructura_id).activo is False
    listed = api_client.get(URL)
    assert listed.data["count"] == 0
    recreated = api_client.post(URL, estructura_payload(), format="json")
    assert recreated.status_code == 201


def test_usuario_sin_permiso_no_ve_catalogo(api_client):
    user = UserFactory()
    _auth(api_client, user)
    response = api_client.get("/api/informes-personalizables/catalogo/")
    assert response.status_code == 403
