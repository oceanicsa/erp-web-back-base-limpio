import pytest

from ewoa.contabilidad.errors.errores_tipo_comprobante import (
    TipoComprobantePermissionError,
)
from ewoa.contabilidad.models.tipo_comprobante import ClaseDocumentoComprobanteChoices
from ewoa.contabilidad.services.tipo_comprobante_service import TipoComprobanteService
from ewoa.contabilidad.tests.factories import TipoComprobanteFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/tipos-comprobantes/"


@pytest.mark.django_db
def test_list_retorna_200_y_mensaje(api_client, admin):
    api_client.force_authenticate(user=admin)
    TipoComprobanteFactory(codigo="FV", descripcion="Factura venta")
    response = api_client.get(URL)
    assert response.status_code == 200
    assert response.data["message"] == "Tipos de documento contabilidad"
    assert isinstance(response.data["data"], list)
    assert len(response.data["data"]) == 1


@pytest.mark.django_db
def test_list_ordenado_por_codigo(api_client, admin):
    api_client.force_authenticate(user=admin)
    TipoComprobanteFactory(codigo="NC", descripcion="Nota crédito")
    TipoComprobanteFactory(codigo="FV", descripcion="Factura venta")
    TipoComprobanteFactory(codigo="ND", descripcion="Nota débito")

    response = api_client.get(URL)

    assert response.status_code == 200
    codigos = [item["codigo"] for item in response.data["data"]]
    assert codigos == ["FV", "NC", "ND"]


@pytest.mark.django_db
def test_list_incluye_campos_esperados(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(codigo="FV", descripcion="Factura venta")
    response = api_client.get(URL)
    item = response.data["data"][0]
    assert item["id"] == tipo.id
    assert item["codigo"] == "FV"
    assert item["descripcion"] == tipo.descripcion
    assert item["clase"] == ClaseDocumentoComprobanteChoices.NOTA_CONTABLE
    assert item["clase_desc"] == "Nota Contable"
    assert item["activo"] is True
    assert item["created_at"]
    assert item["updated_at"]


@pytest.mark.django_db
def test_list_sin_permiso_servicio():
    user = UserFactory()
    with pytest.raises(TipoComprobantePermissionError) as exc:
        TipoComprobanteService.validar_permiso_ver(user=user)
    assert exc.value.detail["errors"][0]["code"] == "TIPCOMP_001"


@pytest.mark.django_db
def test_list_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    TipoComprobanteFactory(codigo="FV", descripcion="Factura venta")
    response = api_client.get(URL)
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "TIPCOMP_001"


@pytest.mark.django_db
def test_list_vacio(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(URL)
    assert response.status_code == 200
    assert response.data["message"] == "Tipos de documento contabilidad"
    assert response.data["data"] == []


@pytest.mark.django_db
def test_list_filtra_por_tipo_de_documento(api_client, admin):
    from ewoa.inventory.tests.factories import TipoDocumentoFactory

    api_client.force_authenticate(user=admin)
    tipo_documento = TipoDocumentoFactory(codigo="FV01", descripcion="Factura venta")
    hermano = TipoComprobanteFactory(
        codigo="FV01",
        descripcion="Factura venta contable",
        clase_documento=ClaseDocumentoComprobanteChoices.ORIGEN_INVENTARIOS,
        tipo_de_documento=tipo_documento,
    )
    TipoComprobanteFactory(codigo="NC", descripcion="Nota contable")

    response = api_client.get(URL, {"tipo_de_documento": tipo_documento.pk})

    assert response.status_code == 200
    assert len(response.data["data"]) == 1
    assert response.data["data"][0]["id"] == hermano.id
    assert response.data["data"][0]["tipo_de_documento"] == tipo_documento.pk


@pytest.mark.django_db
def test_list_filtra_por_tipo_de_documento_invalido_retorna_vacio(api_client, admin):
    api_client.force_authenticate(user=admin)
    TipoComprobanteFactory(codigo="FV", descripcion="Factura venta")

    response = api_client.get(URL, {"tipo_de_documento": "no-es-numero"})

    assert response.status_code == 200
    assert response.data["data"] == []


@pytest.mark.django_db
def test_retrieve_retorna_200_y_mensaje(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(codigo="FV", descripcion="Factura venta")
    response = api_client.get(f"{URL}{tipo.id}/")
    assert response.status_code == 200
    assert response.data["message"] == "Tipo de documento contabilidad"
    assert response.data["data"]["id"] == tipo.id
    assert response.data["data"]["codigo"] == "FV"
    assert response.data["data"]["descripcion"] == tipo.descripcion
    assert (
        response.data["data"]["clase"] == ClaseDocumentoComprobanteChoices.NOTA_CONTABLE
    )
    assert response.data["data"]["clase_desc"] == "Nota Contable"
    assert response.data["data"]["activo"] is True
    assert response.data["data"]["created_at"]
    assert response.data["data"]["updated_at"]


@pytest.mark.django_db
def test_retrieve_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    tipo = TipoComprobanteFactory(codigo="FV", descripcion="Factura venta")
    response = api_client.get(f"{URL}{tipo.id}/")
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "TIPCOMP_001"


@pytest.mark.django_db
def test_retrieve_id_inexistente_tipcomp_003(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(f"{URL}999999/")
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "TIPCOMP_003"
