import pytest

from ewoa.inventory.tests.factories import BodegaFactory

URL = "/api/inventario/bodegas/"


@pytest.mark.django_db
def test_partial_update_solo_activo(api_client, admin):
    api_client.force_authenticate(user=admin)
    bodega = BodegaFactory(activo=True)

    response = api_client.patch(
        f"{URL}{bodega.id}/",
        {"activo": False},
        format="json",
    )

    assert response.status_code == 200
    assert response.data["message"] == "Bodega modificada exitosamente"
    assert response.data["data"]["activo"] is False
    assert response.data["data"]["descripcion"] == bodega.descripcion
    assert response.data["data"]["prefijo"] == bodega.prefijo

    bodega.refresh_from_db()
    assert bodega.activo is False
