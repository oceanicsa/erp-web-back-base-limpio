import pytest

from ewoa.contabilidad.models.cuenta_base_retencion import CuentaBaseRetencion
from ewoa.contabilidad.tests.factories import CuentaBaseRetencionFactory
from ewoa.users.tests.factories import UserFactory

URL_EXPORTAR = "/api/contabilidad/cuenta-base/exportar/"
URL_IMPRIMIR = "/api/contabilidad/cuenta-base/imprimir/"


def test_obtener_columnas_exportar():
    columnas = CuentaBaseRetencion.obtener_columnas_exportar()
    llaves = {col.llave for col in columnas}
    assert "cuenta_contable.cuenta_contable" in llaves
    assert "monto_minimo" in llaves
    assert "porcentaje" in llaves
    assert "fecha" in llaves


@pytest.mark.django_db
def test_exportar_retorna_excel(api_client, admin):
    api_client.force_authenticate(user=admin)
    CuentaBaseRetencionFactory()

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
    CuentaBaseRetencionFactory()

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


@pytest.mark.django_db
def test_imprimir_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    response = api_client.get(URL_IMPRIMIR)
    assert response.status_code == 403
