import pytest

from ewoa.contabilidad.models.tipo_comprobante_consecutivo import (
    TipoComprobanteConsecutivo,
)
from ewoa.contabilidad.tests.factories import (
    TipoComprobanteConsecutivoFactory,
    TipoComprobanteFactory,
)
from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.users.tests.factories import UserFactory

URL_EXPORTAR = "/api/contabilidad/consecutivos-tipos-comprobantes/exportar/"
URL_IMPRIMIR = "/api/contabilidad/consecutivos-tipos-comprobantes/imprimir/"


def test_obtener_columnas_exportar():
    columnas = TipoComprobanteConsecutivo.obtener_columnas_exportar()
    llaves = {col.llave for col in columnas}
    assert llaves == {
        "tipo_comprobante.codigo",
        "tipo_comprobante.descripcion",
        "bodega.descripcion",
        "consecutivo",
        "created_at",
        "updated_at",
    }


@pytest.mark.django_db
def test_exportar_retorna_excel(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(codigo="FV", descripcion="Factura venta")
    bodega = BodegaFactory(descripcion="Bodega principal", activo=True)
    TipoComprobanteConsecutivoFactory(
        tipo_comprobante=tipo,
        bodega=bodega,
        consecutivo=10,
    )

    response = api_client.get(URL_EXPORTAR)

    assert response.status_code == 200
    assert (
        response["Content-Type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert "attachment" in response["Content-Disposition"]
    assert len(response.content) > 0


@pytest.mark.django_db
def test_imprimir_retorna_pdf(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(codigo="NC", descripcion="Nota crédito")
    bodega = BodegaFactory(descripcion="Bodega norte", activo=True)
    TipoComprobanteConsecutivoFactory(
        tipo_comprobante=tipo,
        bodega=bodega,
        consecutivo=5,
    )

    response = api_client.get(URL_IMPRIMIR)

    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    contenido = b"".join(response.streaming_content)
    assert len(contenido) > 0


@pytest.mark.django_db
def test_exportar_sin_registros(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(URL_EXPORTAR)
    assert response.status_code == 200
    assert len(response.content) > 0


@pytest.mark.django_db
def test_exportar_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    response = api_client.get(URL_EXPORTAR)
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "TPCPCON_001"


@pytest.mark.django_db
def test_imprimir_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    response = api_client.get(URL_IMPRIMIR)
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "TPCPCON_001"
