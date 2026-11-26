import pytest

from ewoa.audit.models import LogEntry
from ewoa.contabilidad.errors import PlanDeCuentasPermissionError
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas, TipoCuentaChoices
from ewoa.contabilidad.services.plan_de_cuentas_service import PlanDeCuentasService
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/plan-de-cuentas/"


def _delete(api_client, cuenta_id, **body):
    return api_client.delete(f"{URL}{cuenta_id}/", body or {}, format="json")


@pytest.mark.django_db
def test_delete_ok_sin_hijas_ni_movimientos(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        lambda _cuenta: False,
    )
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    cuenta_id = cuenta.id
    response = _delete(api_client, cuenta_id)
    assert response.status_code == 200
    assert response.data["message"] == "Cuenta Contable eliminada exitosamente"
    assert response.data["data"]["id"] == cuenta_id
    assert not PlanDeCuentas.objects.filter(pk=cuenta_id).exists()


@pytest.mark.django_db
def test_delete_hoja_sin_remover_hijas(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        lambda _cuenta: False,
    )
    api_client.force_authenticate(user=admin)
    padre = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    hoja = PlanDeCuentasFactory(
        cuenta_contable="11",
        cuenta_padre=padre,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    response = _delete(api_client, hoja.id)
    assert response.status_code == 200
    assert not PlanDeCuentas.objects.filter(pk=hoja.id).exists()
    assert PlanDeCuentas.objects.filter(pk=padre.id).exists()


@pytest.mark.django_db
def test_delete_con_remover_hijas_elimina_jerarquia(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        lambda _cuenta: False,
    )
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    nivel2 = PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=raiz)
    nivel3 = PlanDeCuentasFactory(
        cuenta_contable="1105",
        cuenta_padre=nivel2,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    response = _delete(
        api_client,
        raiz.id,
        remover_cuentas_hijas=True,
    )
    assert response.status_code == 200
    assert PlanDeCuentas.objects.count() == 0


@pytest.mark.django_db
def test_delete_sin_enviar_remover_hijas_asume_false(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        lambda _cuenta: False,
    )
    api_client.force_authenticate(user=admin)
    padre = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=padre)
    before = PlanDeCuentas.objects.count()
    response = _delete(api_client, padre.id)
    assert response.status_code == 400
    assert PlanDeCuentas.objects.count() == before


@pytest.mark.django_db
@pytest.mark.auditlog
def test_delete_genera_log_auditoria(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        lambda _cuenta: False,
    )
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    before = LogEntry.objects.get_for_model(PlanDeCuentas).count()
    response = _delete(api_client, cuenta.id)
    assert response.status_code == 200
    after = LogEntry.objects.get_for_model(PlanDeCuentas).count()
    assert after == before + 1
    ultimo = (
        LogEntry.objects.get_for_model(PlanDeCuentas).order_by("-timestamp").first()
    )
    assert ultimo.action == LogEntry.ACTIONS.delete
    assert "1" in (ultimo.object_repr or "")


@pytest.mark.django_db
@pytest.mark.auditlog
def test_delete_jerarquia_genera_log_por_cada_cuenta(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        lambda _cuenta: False,
    )
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=raiz)
    before = LogEntry.objects.get_for_model(PlanDeCuentas).count()
    response = _delete(api_client, raiz.id, remover_cuentas_hijas=True)
    assert response.status_code == 200
    after = LogEntry.objects.get_for_model(PlanDeCuentas).count()
    assert after == before + 2


@pytest.mark.django_db
def test_delete_id_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = _delete(api_client, 999999)
    assert response.status_code == 404


@pytest.mark.django_db
def test_delete_rechaza_si_tiene_movimientos(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        lambda _cuenta: True,
    )
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    response = _delete(api_client, cuenta.id)
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_005"
    assert PlanDeCuentas.objects.filter(pk=cuenta.id).exists()


@pytest.mark.django_db
def test_delete_remover_hijas_rechaza_si_principal_tiene_movimientos(
    api_client, admin, monkeypatch
):
    def _movimientos(cuenta):
        return cuenta.cuenta_contable == "1"

    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        _movimientos,
    )
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=raiz)
    before = PlanDeCuentas.objects.count()
    response = _delete(api_client, raiz.id, remover_cuentas_hijas=True)
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_005"
    assert PlanDeCuentas.objects.count() == before


@pytest.mark.django_db
def test_delete_remover_hijas_rechaza_si_hija_detalle_tiene_movimientos(
    api_client, admin, monkeypatch
):
    def _movimientos(cuenta):
        return cuenta.cuenta_contable == "1105"

    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        _movimientos,
    )
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    nivel2 = PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=raiz)
    PlanDeCuentasFactory(
        cuenta_contable="1105",
        cuenta_padre=nivel2,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    before = PlanDeCuentas.objects.count()
    response = _delete(api_client, raiz.id, remover_cuentas_hijas=True)
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_005"
    assert PlanDeCuentas.objects.count() == before


@pytest.mark.django_db
def test_delete_remover_hijas_ok_si_hija_detalle_sin_movimientos(
    api_client, admin, monkeypatch
):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        lambda _cuenta: False,
    )
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    nivel2 = PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=raiz)
    detalle = PlanDeCuentasFactory(
        cuenta_contable="1105",
        cuenta_padre=nivel2,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    response = _delete(api_client, raiz.id, remover_cuentas_hijas=True)
    assert response.status_code == 200
    assert not PlanDeCuentas.objects.filter(pk=detalle.id).exists()


@pytest.mark.django_db
def test_delete_rechaza_si_tiene_hijas_y_remover_false(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        lambda _cuenta: False,
    )
    api_client.force_authenticate(user=admin)
    padre = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=padre)
    response = _delete(api_client, padre.id, remover_cuentas_hijas=False)
    assert response.status_code == 400
    assert PlanDeCuentas.objects.filter(pk=padre.id).exists()


@pytest.mark.django_db
def test_delete_rechaza_descendiente_multinivel_sin_remover_hijas(
    api_client, admin, monkeypatch
):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        lambda _cuenta: False,
    )
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    nivel2 = PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=raiz)
    PlanDeCuentasFactory(cuenta_contable="1105", cuenta_padre=nivel2)
    response = _delete(api_client, raiz.id, remover_cuentas_hijas=False)
    assert response.status_code == 400
    assert PlanDeCuentas.objects.count() == 3


@pytest.mark.django_db
def test_delete_remover_hijas_rechaza_mayor_sin_movimientos_y_detalle_con_movimientos(
    api_client, admin, monkeypatch
):
    def _movimientos(cuenta):
        return cuenta.tipo_cuenta == TipoCuentaChoices.DETALLE

    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        _movimientos,
    )
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    nivel2 = PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=raiz)
    PlanDeCuentasFactory(
        cuenta_contable="1105",
        cuenta_padre=nivel2,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    before = PlanDeCuentas.objects.count()
    response = _delete(api_client, raiz.id, remover_cuentas_hijas=True)
    assert response.status_code == 400
    assert PlanDeCuentas.objects.count() == before


@pytest.mark.django_db
def test_delete_falla_no_registra_log_exito(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        lambda _cuenta: True,
    )
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    before = LogEntry.objects.get_for_model(PlanDeCuentas).count()
    response = _delete(api_client, cuenta.id)
    assert response.status_code == 400
    after = LogEntry.objects.get_for_model(PlanDeCuentas).count()
    assert after == before


@pytest.mark.django_db
def test_delete_remover_cuentas_hijas_tipo_invalido(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    response = _delete(api_client, cuenta.id, remover_cuentas_hijas="si")
    assert response.status_code == 400
    assert PlanDeCuentas.objects.filter(pk=cuenta.id).exists()


@pytest.mark.django_db
def test_delete_sin_permiso(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    with pytest.raises(PlanDeCuentasPermissionError):
        PlanDeCuentasService.eliminar(
            user=user,
            cuenta=cuenta,
            remover_cuentas_hijas=False,
        )


@pytest.mark.django_db
def test_delete_multiples_niveles_sin_movimientos(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        lambda _cuenta: False,
    )
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    n2 = PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=raiz)
    n3 = PlanDeCuentasFactory(cuenta_contable="1105", cuenta_padre=n2)
    PlanDeCuentasFactory(
        cuenta_contable="110505",
        cuenta_padre=n3,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    response = _delete(api_client, raiz.id, remover_cuentas_hijas=True)
    assert response.status_code == 200
    assert PlanDeCuentas.objects.count() == 0
