import pytest

from ewoa.contabilidad.errors import TipoComprobanteConsecutivoPermissionError
from ewoa.contabilidad.services.tipo_comprobante_consecutivo_service import (
    TipoComprobanteConsecutivoService,
)
from ewoa.contabilidad.tests.factories import (
    TipoComprobanteConsecutivoFactory,
    TipoComprobanteFactory,
)
from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/consecutivos-tipos-comprobantes/"


@pytest.mark.django_db
def test_list_retorna_200_y_mensaje(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(codigo="FV", descripcion="Factura venta")
    bodega = BodegaFactory(descripcion="Bodega principal", activo=True)
    TipoComprobanteConsecutivoFactory(
        tipo_comprobante=tipo,
        bodega=bodega,
        consecutivo=10,
    )
    response = api_client.get(URL)
    assert response.status_code == 200
    assert response.data["message"] == "Consecutivos Tipos de Comprobantes"
    assert len(response.data["data"]) == 1
    item = response.data["data"][0]
    assert item["tipo_comprobante"] == tipo.id
    assert item["tipo_comprobante_cod"] == "FV"
    assert item["bodega_desc"] == bodega.descripcion
    assert item["consecutivo"] == 10


@pytest.mark.django_db
def test_list_ordenado_por_tipo_y_bodega(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo_a = TipoComprobanteFactory(codigo="AA", descripcion="Tipo A")
    tipo_b = TipoComprobanteFactory(codigo="BB", descripcion="Tipo B")
    b1 = BodegaFactory(descripcion="Bodega 1", activo=True)
    b2 = BodegaFactory(descripcion="Bodega 2", activo=True)
    TipoComprobanteConsecutivoFactory(tipo_comprobante=tipo_b, bodega=b1)
    TipoComprobanteConsecutivoFactory(tipo_comprobante=tipo_a, bodega=b2)
    TipoComprobanteConsecutivoFactory(tipo_comprobante=tipo_a, bodega=b1)

    response = api_client.get(URL)

    assert response.status_code == 200
    cods = [item["tipo_comprobante_cod"] for item in response.data["data"]]
    assert cods == ["AA", "AA", "BB"]


@pytest.mark.django_db
def test_list_vacio(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(URL)
    assert response.status_code == 200
    assert response.data["data"] == []


@pytest.mark.django_db
def test_list_sin_permiso_servicio():
    user = UserFactory()
    with pytest.raises(TipoComprobanteConsecutivoPermissionError) as exc:
        TipoComprobanteConsecutivoService.validar_permiso_ver(user=user)
    assert exc.value.detail["errors"][0]["code"] == "TPCPCON_001"


@pytest.mark.django_db
def test_list_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    response = api_client.get(URL)
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "TPCPCON_001"


@pytest.mark.django_db
def test_retrieve_retorna_200_y_mensaje(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = TipoComprobanteConsecutivoFactory(consecutivo=7)
    response = api_client.get(f"{URL}{registro.id}/")
    assert response.status_code == 200
    assert response.data["message"] == "Consecutivo Tipos de Comprobante"
    assert response.data["data"]["id"] == registro.id
    assert response.data["data"]["consecutivo"] == 7


@pytest.mark.django_db
def test_retrieve_id_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(f"{URL}999999/")
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "TPCPCON_003"


@pytest.mark.django_db
def test_retrieve_sin_permiso_servicio():
    user = UserFactory()
    registro = TipoComprobanteConsecutivoFactory()
    with pytest.raises(TipoComprobanteConsecutivoPermissionError) as exc:
        TipoComprobanteConsecutivoService.obtener(
            user=user,
            registro_id=registro.id,
        )
    assert exc.value.detail["errors"][0]["code"] == "TPCPCON_001"


@pytest.mark.django_db
def test_retrieve_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    registro = TipoComprobanteConsecutivoFactory()
    response = api_client.get(f"{URL}{registro.id}/")
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "TPCPCON_001"
