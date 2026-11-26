import pytest

from ewoa.contabilidad.errors import PlanDeCuentasPermissionError
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.services.plan_de_cuentas_service import PlanDeCuentasService
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/plan-de-cuentas/"


@pytest.mark.django_db
def test_list_retorna_200_y_mensaje(api_client, admin):
    api_client.force_authenticate(user=admin)
    PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    response = api_client.get(URL)
    assert response.status_code == 200
    assert response.data["message"] == "Cuentas Contables"
    assert isinstance(response.data["data"], list)
    assert len(response.data["data"]) == 1


@pytest.mark.django_db
def test_list_ordenado_por_cuenta_contable(api_client, admin):
    api_client.force_authenticate(user=admin)
    PlanDeCuentasFactory(cuenta_contable="2", cuenta_padre=None)
    PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=None)

    response = api_client.get(URL)

    assert response.status_code == 200
    codigos = [item["cuenta_contable"] for item in response.data["data"]]
    assert codigos == ["1", "11", "2"]


@pytest.mark.django_db
def test_list_incluye_campos_esperados(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="1",
        cuenta_padre=None,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )
    response = api_client.get(URL)
    item = response.data["data"][0]
    assert item["id"] == cuenta.id
    assert item["cuenta_contable"] == "1"
    assert item["descripcion"] == cuenta.descripcion
    assert item["tipo_cuenta"] == cuenta.tipo_cuenta
    assert item["naturaleza"] == cuenta.naturaleza
    assert item["requiere_nit"] == cuenta.requiere_nit
    assert item["requiere_centro_costo"] == cuenta.requiere_centro_costo
    assert item["cuenta_padre_id"] is None
    assert item["activo"] is True
    assert item["created_at"]
    assert item["updated_at"]


@pytest.mark.django_db
def test_list_sin_permiso_servicio():
    user = UserFactory()
    with pytest.raises(PlanDeCuentasPermissionError) as exc:
        PlanDeCuentasService.validar_permiso_ver(user=user)
    assert exc.value.detail["errors"][0]["code"] == "PUC_001"


@pytest.mark.django_db
def test_list_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    response = api_client.get(URL)
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "PUC_001"


@pytest.mark.django_db
def test_list_vacio(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(URL)
    assert response.status_code == 200
    assert response.data["data"] == []


@pytest.mark.django_db
def test_retrieve_retorna_200_y_mensaje(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    response = api_client.get(f"{URL}{cuenta.id}/")
    assert response.status_code == 200
    assert response.data["message"] == "Información Cuenta Contable"
    assert response.data["data"]["id"] == cuenta.id
    assert response.data["data"]["cuenta_contable"] == "1"


@pytest.mark.django_db
def test_retrieve_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    response = api_client.get(f"{URL}{cuenta.id}/")
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "PUC_001"


@pytest.mark.django_db
def test_list_busqueda_codigo_por_prefijo_no_por_contenido(api_client, admin):
    api_client.force_authenticate(user=admin)
    PlanDeCuentasFactory(
        cuenta_contable="45", cuenta_padre=None, descripcion="Cuenta 45"
    )
    PlanDeCuentasFactory(
        cuenta_contable="4505", cuenta_padre=None, descripcion="Subcuenta 45"
    )
    PlanDeCuentasFactory(
        cuenta_contable="120545", cuenta_padre=None, descripcion="Transporte"
    )

    response = api_client.get(URL, {"search": "45"})

    assert response.status_code == 200
    codigos = {item["cuenta_contable"] for item in response.data["data"]}
    assert codigos == {"45", "4505"}


@pytest.mark.django_db
def test_list_busqueda_descripcion_por_contenido(api_client, admin):
    api_client.force_authenticate(user=admin)
    PlanDeCuentasFactory(
        cuenta_contable="1105", cuenta_padre=None, descripcion="Caja general"
    )
    PlanDeCuentasFactory(
        cuenta_contable="1110", cuenta_padre=None, descripcion="Bancos"
    )

    response = api_client.get(URL, {"search": "caja"})

    assert response.status_code == 200
    codigos = [item["cuenta_contable"] for item in response.data["data"]]
    assert codigos == ["1105"]


@pytest.mark.django_db
def test_retrieve_id_inexistente_puc_003(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(f"{URL}999999/")
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "PUC_003"
