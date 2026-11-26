import pytest

from ewoa.audit.models import LogEntry
from ewoa.contabilidad.models.dian_exogena import DianExogenaCuentaContable
from ewoa.contabilidad.tests.factories_dian_exogena import (
    DianExogenaCuentaContableFactory,
)
from ewoa.users.tests.factories import UserFactory

URL_EXPORTAR = "/api/contabilidad/informacion-exogena/cuenta/exportar/"
URL_IMPRIMIR = "/api/contabilidad/informacion-exogena/cuenta/imprimir/"


def test_obtener_columnas_exportar():
    columnas = DianExogenaCuentaContable.obtener_columnas_exportar()
    llaves = {col.llave for col in columnas}
    assert "concepto.concepto" in llaves
    assert "cuenta_contable.cuenta_contable" in llaves
    assert "modo_calculo_valor" in llaves


@pytest.mark.django_db
def test_exportar_retorna_excel(api_client, admin):
    api_client.force_authenticate(user=admin)
    DianExogenaCuentaContableFactory()
    before = LogEntry.objects.count()

    response = api_client.get(URL_EXPORTAR)

    assert response.status_code == 200
    assert (
        response["Content-Type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert len(response.content) > 0
    assert LogEntry.objects.count() == before + 1
    ultimo = LogEntry.objects.order_by("-timestamp").first()
    assert ultimo.additional_data.get("origen") == "Cuenta Concepto Exógena"
    assert ultimo.additional_data.get("tipo_accion") == "exportar"


@pytest.mark.django_db
def test_imprimir_retorna_pdf(api_client, admin):
    api_client.force_authenticate(user=admin)
    DianExogenaCuentaContableFactory()
    before = LogEntry.objects.count()

    response = api_client.get(URL_IMPRIMIR)

    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    contenido = b"".join(response.streaming_content)
    assert len(contenido) > 0
    assert LogEntry.objects.count() == before + 1
    ultimo = LogEntry.objects.order_by("-timestamp").first()
    assert ultimo.additional_data.get("origen") == "Cuenta Concepto Exógena"
    assert ultimo.additional_data.get("tipo_accion") == "imprimir"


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
