import pytest

from ewoa.contabilidad.models.forma_pago_cuenta_contable import FormaPagoCuentaContable
from ewoa.contabilidad.tests.factories import FormaPagoCuentaContableFactory
from ewoa.users.tests.factories import UserFactory

URL_EXPORTAR = "/api/contabilidad/forma-pago-cuenta-contable/exportar/"
URL_IMPRIMIR = "/api/contabilidad/forma-pago-cuenta-contable/imprimir/"


def test_obtener_columnas_exportar():
    columnas = FormaPagoCuentaContable.obtener_columnas_exportar()
    llaves = {col.llave for col in columnas}
    assert llaves == {
        "forma_pago_desc",
        "clase_documento_desc",
        "clase_documento_naturaleza_desc",
        "cuenta_contable_cuenta",
        "cuenta_contable_desc",
        "created_at",
    }


@pytest.mark.django_db
def test_exportar_retorna_excel(api_client, admin):
    api_client.force_authenticate(user=admin)
    FormaPagoCuentaContableFactory()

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
    FormaPagoCuentaContableFactory()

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
    assert response.data["errors"][0]["code"] == "FPPUC_001"


@pytest.mark.django_db
def test_imprimir_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    response = api_client.get(URL_IMPRIMIR)
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "FPPUC_001"
