import pytest

from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.tipo_inventario_cuenta_contable import (
    TipoInventarioCuentaContable,
)
from ewoa.contabilidad.tests.factories import (
    PlanDeCuentasFactory,
    TipoInventarioCuentaContableFactory,
)
from ewoa.users.tests.factories import UserFactory

URL_EXPORTAR = "/api/contabilidad/tipo-inventario-cuenta-contable/exportar/"
URL_IMPRIMIR = "/api/contabilidad/tipo-inventario-cuenta-contable/imprimir/"


def test_obtener_columnas_exportar():
    columnas = TipoInventarioCuentaContable.obtener_columnas_exportar()
    llaves = {col.llave for col in columnas}
    assert "tipo_inventario_desc" in llaves
    assert "cuenta_contable_proceso_cuenta" in llaves
    assert "cuenta_contable_icui_cuenta" in llaves
    assert "cuenta_contable_icui_desc" in llaves


@pytest.mark.django_db
def test_exportar_retorna_excel(api_client, admin):
    api_client.force_authenticate(user=admin)
    TipoInventarioCuentaContableFactory()
    response = api_client.get(URL_EXPORTAR)
    assert response.status_code == 200
    assert (
        response["Content-Type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert len(response.content) > 0


@pytest.mark.django_db
def test_imprimir_retorna_pdf(api_client, admin):
    api_client.force_authenticate(user=admin)
    TipoInventarioCuentaContableFactory()
    response = api_client.get(URL_IMPRIMIR)
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    contenido = b"".join(response.streaming_content)
    assert len(contenido) > 0


@pytest.mark.django_db
def test_update_ok_cambia_cuenta_proceso(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = TipoInventarioCuentaContableFactory()
    nueva_cuenta = PlanDeCuentasFactory(
        cuenta_contable="613501",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    response = api_client.put(
        f"/api/contabilidad/tipo-inventario-cuenta-contable/{registro.id}/",
        {"cuenta_contable_proceso": nueva_cuenta.id},
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["cuenta_contable_proceso"] == nueva_cuenta.id
    registro.refresh_from_db()
    assert registro.cuenta_contable_proceso_id == nueva_cuenta.id


@pytest.mark.django_db
def test_exportar_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    response = api_client.get(URL_EXPORTAR)
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "TINVPUC_001"
