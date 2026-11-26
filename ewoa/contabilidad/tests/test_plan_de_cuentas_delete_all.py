import pytest

from ewoa.contabilidad.errors import PlanDeCuentasPermissionError
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas, TipoCuentaChoices
from ewoa.contabilidad.services.plan_de_cuentas_service import PlanDeCuentasService
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory
from ewoa.users.tests.factories import UserFactory

URL_DELETE_ALL = "/api/contabilidad/plan-de-cuentas/delete-all/"


@pytest.mark.django_db
def test_delete_all_elimina_todas_sin_movimientos(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        lambda _cuenta: False,
    )
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(cuenta_contable="99001", cuenta_padre=None)
    PlanDeCuentasFactory(cuenta_contable="9900101", cuenta_padre=raiz)
    PlanDeCuentasFactory(
        cuenta_contable="99002",
        cuenta_padre=None,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    total_antes = PlanDeCuentas.objects.count()

    response = api_client.post(URL_DELETE_ALL, {}, format="json")

    assert response.status_code == 200
    assert response.data["message"] == "Cuentas eliminadas exitosamente"
    assert response.data["data"]["eliminados"] == total_antes
    assert response.data["data"]["no_eliminados"] == 0
    assert PlanDeCuentas.objects.count() == 0


@pytest.mark.django_db
def test_delete_all_conserva_en_uso_y_antecesores(api_client, admin, monkeypatch):
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(cuenta_contable="99101", cuenta_padre=None)
    nivel2 = PlanDeCuentasFactory(cuenta_contable="9910101", cuenta_padre=raiz)
    en_uso = PlanDeCuentasFactory(
        cuenta_contable="991010101",
        cuenta_padre=nivel2,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    PlanDeCuentasFactory(
        cuenta_contable="991010102",
        cuenta_padre=nivel2,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    otra_raiz = PlanDeCuentasFactory(cuenta_contable="99102", cuenta_padre=None)
    PlanDeCuentasFactory(
        cuenta_contable="9910201",
        cuenta_padre=otra_raiz,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )

    def _protegidos():
        return set(
            PlanDeCuentas.objects.filter(
                cuenta_contable__in={"99101", "9910101", "991010101"},
            ).values_list("id", flat=True)
        )

    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._obtener_cuentas_protegidas",
        _protegidos,
    )
    total_antes = PlanDeCuentas.objects.count()
    protegidos_count = len(_protegidos())

    response = api_client.post(URL_DELETE_ALL, {}, format="json")

    assert response.status_code == 200
    assert response.data["data"]["eliminados"] == total_antes - protegidos_count
    assert response.data["data"]["no_eliminados"] == protegidos_count
    restantes = set(PlanDeCuentas.objects.values_list("cuenta_contable", flat=True))
    assert restantes == {"99101", "9910101", "991010101"}
    assert PlanDeCuentas.objects.filter(pk=en_uso.id).exists()


@pytest.mark.django_db
def test_delete_all_sin_cuentas_retorna_cero(api_client, admin):
    api_client.force_authenticate(user=admin)
    if PlanDeCuentas.objects.exists():
        pytest.skip("BD de prueba con PUC precargado; no aplica escenario vacío")
    response = api_client.post(URL_DELETE_ALL, {}, format="json")
    assert response.status_code == 200
    assert response.data["data"]["eliminados"] == 0
    assert response.data["data"]["no_eliminados"] == 0


@pytest.mark.django_db
def test_delete_all_sin_permiso(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    with pytest.raises(PlanDeCuentasPermissionError) as exc:
        PlanDeCuentasService.eliminar_todas(user=user)
    assert exc.value.detail["errors"][0]["code"] == "PUC_001"
