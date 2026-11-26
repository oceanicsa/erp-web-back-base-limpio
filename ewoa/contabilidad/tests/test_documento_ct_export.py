import pytest

from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.tests.factories import DocumentoCtFactory
from ewoa.users.tests.factories import UserFactory

URL_EXPORTAR = "/api/contabilidad/documentos-ct/exportar/"
URL_IMPRIMIR = "/api/contabilidad/documentos-ct/imprimir/"


def test_obtener_columnas_exportar():
    columnas = DocumentoCt.obtener_columnas_exportar()
    llaves = {col.llave for col in columnas}
    assert "tipo_comprobante.codigo" in llaves
    assert "prefijo" in llaves
    assert "numero_documento" in llaves
    assert "total_debitos" in llaves
    assert "total_creditos" in llaves
    assert "anulado" in llaves


@pytest.mark.django_db
def test_exportar_retorna_excel(api_client, admin):
    api_client.force_authenticate(user=admin)
    DocumentoCtFactory(usuario=admin, prefijo="B01", numero_documento=10)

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
    documento = DocumentoCtFactory(usuario=admin, prefijo="B02", numero_documento=11)

    response = api_client.get(
        URL_IMPRIMIR,
        {"tipo_comprobante": documento.tipo_comprobante_id},
    )

    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    contenido = b"".join(response.streaming_content)
    assert contenido[:4] == b"%PDF"
    assert len(contenido) > 0


@pytest.mark.django_db
def test_exportar_sin_permiso(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    response = api_client.get(URL_EXPORTAR)
    assert response.status_code == 403
