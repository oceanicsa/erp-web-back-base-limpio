import pytest

from ewoa.audit.models import LogEntry
from ewoa.contabilidad.errors import TipoComprobanteConsecutivoPermissionError
from ewoa.contabilidad.models.tipo_comprobante_consecutivo import (
    TipoComprobanteConsecutivo,
)
from ewoa.contabilidad.services.tipo_comprobante_consecutivo_service import (
    TipoComprobanteConsecutivoService,
)
from ewoa.contabilidad.tests.factories import (
    TipoComprobanteConsecutivoFactory,
    TipoComprobanteFactory,
)
from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/consecutivos-tipos-comprobantes/"


@pytest.mark.django_db
def test_update_ok(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = TipoComprobanteConsecutivoFactory(consecutivo=1)
    response = api_client.put(
        f"{URL}{registro.id}/",
        {"consecutivo": 25},
        format="json",
    )
    assert response.status_code == 200
    assert response.data["message"] == "Consecutivo modificado exitosamente"
    assert response.data["data"]["consecutivo"] == 25
    assert response.data["data"]["tipo_comprobante"] == registro.tipo_comprobante_id
    assert response.data["data"]["bodega"] == registro.bodega_id
    registro.refresh_from_db()
    assert registro.consecutivo == 25


@pytest.mark.django_db
@pytest.mark.parametrize("consecutivo", [0, 100])
def test_update_acepta_cero_y_positivo(api_client, admin, consecutivo):
    api_client.force_authenticate(user=admin)
    registro = TipoComprobanteConsecutivoFactory(consecutivo=5)
    response = api_client.put(
        f"{URL}{registro.id}/",
        {"consecutivo": consecutivo},
        format="json",
    )
    assert response.status_code == 200
    registro.refresh_from_db()
    assert registro.consecutivo == consecutivo


@pytest.mark.django_db
def test_update_solo_modifica_consecutivo(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = TipoComprobanteConsecutivoFactory(consecutivo=3)
    otro_tipo = TipoComprobanteFactory(codigo="NC", descripcion="Nota crédito")
    otra_bodega = BodegaFactory(descripcion="Otra bodega", activo=True)
    tipo_id = registro.tipo_comprobante_id
    bodega_id = registro.bodega_id

    response = api_client.put(
        f"{URL}{registro.id}/",
        {
            "consecutivo": 99,
            "tipo_comprobante": otro_tipo.id,
            "bodega": otra_bodega.id,
        },
        format="json",
    )

    assert response.status_code == 200
    registro.refresh_from_db()
    assert registro.consecutivo == 99
    assert registro.tipo_comprobante_id == tipo_id
    assert registro.bodega_id == bodega_id


@pytest.mark.django_db
@pytest.mark.auditlog
def test_update_genera_log_auditoria(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = TipoComprobanteConsecutivoFactory(consecutivo=1)
    before = LogEntry.objects.get_for_model(TipoComprobanteConsecutivo).count()
    response = api_client.put(
        f"{URL}{registro.id}/",
        {"consecutivo": 2},
        format="json",
    )
    assert response.status_code == 200
    after = LogEntry.objects.get_for_model(TipoComprobanteConsecutivo).count()
    assert after == before + 1


@pytest.mark.django_db
def test_update_rechaza_sin_consecutivo(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = TipoComprobanteConsecutivoFactory()
    response = api_client.put(f"{URL}{registro.id}/", {}, format="json")
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TPCPCON_004"
    assert response.data["errors"][0]["field"] == "consecutivo"


@pytest.mark.django_db
def test_update_id_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.put(f"{URL}999999/", {"consecutivo": 1}, format="json")
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "TPCPCON_003"


@pytest.mark.parametrize("consecutivo", [-1, "abc", "10.5", 2.5])
@pytest.mark.django_db
def test_update_rechaza_consecutivo_invalido(api_client, admin, consecutivo):
    api_client.force_authenticate(user=admin)
    registro = TipoComprobanteConsecutivoFactory(consecutivo=10)
    response = api_client.put(
        f"{URL}{registro.id}/",
        {"consecutivo": consecutivo},
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TPCPCON_006"
    registro.refresh_from_db()
    assert registro.consecutivo == 10


@pytest.mark.django_db
def test_update_sin_permiso_servicio():
    user = UserFactory()
    registro = TipoComprobanteConsecutivoFactory(consecutivo=1)
    with pytest.raises(TipoComprobanteConsecutivoPermissionError) as exc:
        TipoComprobanteConsecutivoService.modificar(
            user=user,
            registro=registro,
            payload={"consecutivo": 5},
        )
    assert exc.value.detail["errors"][0]["code"] == "TPCPCON_001"


@pytest.mark.django_db
def test_update_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    registro = TipoComprobanteConsecutivoFactory(consecutivo=1)
    response = api_client.put(
        f"{URL}{registro.id}/",
        {"consecutivo": 99},
        format="json",
    )
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "TPCPCON_001"
    registro.refresh_from_db()
    assert registro.consecutivo == 1


@pytest.mark.django_db
def test_update_falla_validacion_no_modifica_ni_log(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = TipoComprobanteConsecutivoFactory(consecutivo=7)
    before_log = LogEntry.objects.get_for_model(TipoComprobanteConsecutivo).count()

    response = api_client.put(
        f"{URL}{registro.id}/",
        {"consecutivo": -5},
        format="json",
    )

    assert response.status_code == 400
    registro.refresh_from_db()
    assert registro.consecutivo == 7
    assert (
        LogEntry.objects.get_for_model(TipoComprobanteConsecutivo).count() == before_log
    )
