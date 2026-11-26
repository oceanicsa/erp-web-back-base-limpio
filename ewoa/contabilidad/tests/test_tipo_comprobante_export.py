import pytest

from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.contabilidad.tests.factories import TipoComprobanteFactory

URL_EXPORTAR = "/api/contabilidad/tipos-comprobantes/exportar/"
URL_IMPRIMIR = "/api/contabilidad/tipos-comprobantes/imprimir/"


def test_obtener_columnas_exportar():
    columnas = TipoComprobante.obtener_columnas_exportar()
    llaves = {col.llave for col in columnas}
    assert llaves == {
        "codigo",
        "descripcion",
        "clase_desc",
        "activo",
        "created_at",
        "updated_at",
    }


@pytest.mark.django_db
def test_exportar_retorna_excel(api_client, admin):
    api_client.force_authenticate(user=admin)
    TipoComprobanteFactory(codigo="FV", descripcion="Factura venta")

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
    TipoComprobanteFactory(codigo="NC", descripcion="Nota crédito")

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
