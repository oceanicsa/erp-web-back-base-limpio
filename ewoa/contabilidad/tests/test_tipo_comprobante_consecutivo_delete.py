import pytest

from ewoa.audit.models import LogEntry
from ewoa.contabilidad.errors import TipoComprobanteConsecutivoPermissionError
from ewoa.contabilidad.models.tipo_comprobante_consecutivo import (
    TipoComprobanteConsecutivo,
)
from ewoa.contabilidad.services.tipo_comprobante_consecutivo_service import (
    TipoComprobanteConsecutivoService,
)
from ewoa.contabilidad.tests.factories import TipoComprobanteConsecutivoFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/consecutivos-tipos-comprobantes/"


@pytest.mark.django_db
def test_delete_ok(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = TipoComprobanteConsecutivoFactory(consecutivo=5)
    registro_id = registro.id
    response = api_client.delete(f"{URL}{registro_id}/")
    assert response.status_code == 200
    assert response.data["message"] == "Consecutivo eliminado exitosamente"
    assert response.data["data"]["id"] == registro_id
    assert response.data["data"]["consecutivo"] == 5
    assert not TipoComprobanteConsecutivo.objects.filter(pk=registro_id).exists()


@pytest.mark.django_db
@pytest.mark.auditlog
def test_delete_genera_log_auditoria(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = TipoComprobanteConsecutivoFactory(consecutivo=1)
    before = LogEntry.objects.get_for_model(TipoComprobanteConsecutivo).count()
    response = api_client.delete(f"{URL}{registro.id}/")
    assert response.status_code == 200
    after = LogEntry.objects.get_for_model(TipoComprobanteConsecutivo).count()
    assert after == before + 1
    ultimo = (
        LogEntry.objects.get_for_model(TipoComprobanteConsecutivo)
        .order_by("-timestamp")
        .first()
    )
    assert ultimo.action == LogEntry.ACTIONS.delete


@pytest.mark.django_db
def test_delete_no_afecta_otros_registros(api_client, admin):
    api_client.force_authenticate(user=admin)
    a = TipoComprobanteConsecutivoFactory(consecutivo=1)
    b = TipoComprobanteConsecutivoFactory(consecutivo=2)
    response = api_client.delete(f"{URL}{a.id}/")
    assert response.status_code == 200
    assert not TipoComprobanteConsecutivo.objects.filter(pk=a.id).exists()
    assert TipoComprobanteConsecutivo.objects.filter(pk=b.id).exists()


@pytest.mark.django_db
def test_delete_sin_permiso_servicio():
    user = UserFactory()
    registro = TipoComprobanteConsecutivoFactory()
    with pytest.raises(TipoComprobanteConsecutivoPermissionError) as exc:
        TipoComprobanteConsecutivoService.eliminar(user=user, registro=registro)
    assert exc.value.detail["errors"][0]["code"] == "TPCPCON_001"
    assert TipoComprobanteConsecutivo.objects.filter(pk=registro.pk).exists()


@pytest.mark.django_db
def test_delete_falla_permiso_no_elimina_ni_log(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    registro = TipoComprobanteConsecutivoFactory()
    before_log = LogEntry.objects.get_for_model(TipoComprobanteConsecutivo).count()

    response = api_client.delete(f"{URL}{registro.id}/")

    assert response.status_code == 403
    assert TipoComprobanteConsecutivo.objects.filter(pk=registro.pk).exists()
    assert (
        LogEntry.objects.get_for_model(TipoComprobanteConsecutivo).count() == before_log
    )


@pytest.mark.django_db
def test_delete_id_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.delete(f"{URL}999999/")
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "TPCPCON_003"


@pytest.mark.django_db
def test_delete_id_ya_eliminado(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = TipoComprobanteConsecutivoFactory()
    registro_id = registro.id
    api_client.delete(f"{URL}{registro_id}/")
    response = api_client.delete(f"{URL}{registro_id}/")
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "TPCPCON_003"
