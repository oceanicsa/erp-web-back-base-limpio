import pytest

from ewoa.audit.models import LogEntry
from ewoa.contabilidad.errors import TipoComprobantePermissionError
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.contabilidad.services.tipo_comprobante_service import TipoComprobanteService
from ewoa.contabilidad.tests.factories import TipoComprobanteFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/tipos-comprobantes/"


@pytest.mark.django_db
def test_delete_ok_sin_movimientos(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.tipo_comprobante_service._tiene_movimientos_asociados",
        lambda _tipo: False,
    )
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(codigo="FV", descripcion="Factura venta")
    tipo_id = tipo.id
    response = api_client.delete(f"{URL}{tipo_id}/")
    assert response.status_code == 200
    assert (
        response.data["message"]
        == "Tipo de documento contabilidad eliminado exitosamente"
    )
    assert response.data["data"]["id"] == tipo_id
    assert response.data["data"]["codigo"] == "FV"
    assert not TipoComprobante.objects.filter(pk=tipo_id).exists()


@pytest.mark.django_db
@pytest.mark.auditlog
def test_delete_genera_log_auditoria(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.tipo_comprobante_service._tiene_movimientos_asociados",
        lambda _tipo: False,
    )
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(codigo="NC", descripcion="Nota crédito")
    before = LogEntry.objects.get_for_model(TipoComprobante).count()
    response = api_client.delete(f"{URL}{tipo.id}/")
    assert response.status_code == 200
    after = LogEntry.objects.get_for_model(TipoComprobante).count()
    assert after == before + 1
    ultimo = (
        LogEntry.objects.get_for_model(TipoComprobante).order_by("-timestamp").first()
    )
    assert ultimo.action == LogEntry.ACTIONS.delete


@pytest.mark.django_db
def test_delete_sin_permiso_servicio():
    user = UserFactory()
    tipo = TipoComprobanteFactory()
    with pytest.raises(TipoComprobantePermissionError) as exc:
        TipoComprobanteService.eliminar(user=user, tipo=tipo)
    assert exc.value.detail["errors"][0]["code"] == "TIPCOMP_001"


@pytest.mark.django_db
def test_delete_id_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.delete(f"{URL}999999/")
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "TIPCOMP_003"


@pytest.mark.django_db
def test_delete_id_ya_eliminado(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.tipo_comprobante_service._tiene_movimientos_asociados",
        lambda _tipo: False,
    )
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    tipo_id = tipo.id
    api_client.delete(f"{URL}{tipo_id}/")
    response = api_client.delete(f"{URL}{tipo_id}/")
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "TIPCOMP_003"


@pytest.mark.django_db
def test_delete_rechaza_si_tiene_movimientos(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.tipo_comprobante_service._tiene_movimientos_asociados",
        lambda _tipo: True,
    )
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    response = api_client.delete(f"{URL}{tipo.id}/")
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TIPCOMP_005"
    assert TipoComprobante.objects.filter(pk=tipo.id).exists()


@pytest.mark.django_db
def test_delete_en_uso_no_modifica_registro(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.tipo_comprobante_service._tiene_movimientos_asociados",
        lambda _tipo: True,
    )
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(codigo="FX", descripcion="En uso")
    response = api_client.delete(f"{URL}{tipo.id}/")
    assert response.status_code == 400
    tipo.refresh_from_db()
    assert tipo.codigo == "FX"
    assert tipo.descripcion == "En uso"


@pytest.mark.django_db
def test_delete_sin_permiso_no_elimina(api_client, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.tipo_comprobante_service._tiene_movimientos_asociados",
        lambda _tipo: False,
    )
    user = UserFactory()
    api_client.force_authenticate(user=user)
    tipo = TipoComprobanteFactory()
    response = api_client.delete(f"{URL}{tipo.id}/")
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "TIPCOMP_001"
    assert TipoComprobante.objects.filter(pk=tipo.id).exists()


@pytest.mark.django_db
def test_delete_falla_no_genera_log(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.tipo_comprobante_service._tiene_movimientos_asociados",
        lambda _tipo: True,
    )
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    before = LogEntry.objects.get_for_model(TipoComprobante).count()
    api_client.delete(f"{URL}{tipo.id}/")
    after = LogEntry.objects.get_for_model(TipoComprobante).count()
    assert after == before
