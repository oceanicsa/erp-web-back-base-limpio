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


def _payload(**overrides):
    data = {
        "tipo_comprobante": None,
        "bodega": None,
        "consecutivo": 0,
    }
    data.update(overrides)
    return data


@pytest.mark.django_db
def test_create_ok(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(codigo="FV", descripcion="Factura venta")
    bodega = BodegaFactory(descripcion="Bodega principal", activo=True)
    before = TipoComprobanteConsecutivo.objects.count()

    response = api_client.post(
        URL,
        _payload(tipo_comprobante=tipo.id, bodega=bodega.id, consecutivo=10),
        format="json",
    )

    assert response.status_code == 201
    assert response.data["message"] == "Consecutivo creado exitosamente"
    data = response.data["data"]
    assert data["tipo_comprobante"] == tipo.id
    assert data["tipo_comprobante_cod"] == "FV"
    assert data["tipo_comprobante_desc"] == "Factura venta"
    assert data["bodega"] == bodega.id
    assert data["bodega_desc"] == bodega.descripcion
    assert data["consecutivo"] == 10
    assert TipoComprobanteConsecutivo.objects.count() == before + 1


@pytest.mark.django_db
def test_create_consecutivo_cero(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    bodega = BodegaFactory(activo=True)
    response = api_client.post(
        URL,
        _payload(tipo_comprobante=tipo.id, bodega=bodega.id, consecutivo=0),
        format="json",
    )
    assert response.status_code == 201
    assert response.data["data"]["consecutivo"] == 0


@pytest.mark.django_db
@pytest.mark.auditlog
def test_create_genera_log_auditoria(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    bodega = BodegaFactory(activo=True)
    before = LogEntry.objects.get_for_model(TipoComprobanteConsecutivo).count()
    response = api_client.post(
        URL,
        _payload(tipo_comprobante=tipo.id, bodega=bodega.id, consecutivo=1),
        format="json",
    )
    assert response.status_code == 201
    after = LogEntry.objects.get_for_model(TipoComprobanteConsecutivo).count()
    assert after == before + 1


@pytest.mark.parametrize(
    "campo",
    ["tipo_comprobante", "bodega", "consecutivo"],
)
@pytest.mark.django_db
def test_create_rechaza_campo_requerido(api_client, admin, campo):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    bodega = BodegaFactory(activo=True)
    payload = _payload(
        tipo_comprobante=tipo.id,
        bodega=bodega.id,
        consecutivo=0,
    )
    del payload[campo]
    response = api_client.post(URL, payload, format="json")
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TPCPCON_004"
    assert response.data["errors"][0]["field"] == campo


@pytest.mark.django_db
def test_create_rechaza_tipo_comprobante_booleano(api_client, admin):
    api_client.force_authenticate(user=admin)
    bodega = BodegaFactory(activo=True)
    response = api_client.post(
        URL,
        _payload(tipo_comprobante=True, bodega=bodega.id),
        format="json",
    )
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "TIPCOMP_003"


@pytest.mark.django_db
def test_create_rechaza_bodega_booleana(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    response = api_client.post(
        URL,
        _payload(tipo_comprobante=tipo.id, bodega=True),
        format="json",
    )
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "BOD_003"


@pytest.mark.django_db
def test_create_rechaza_tipo_comprobante_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    bodega = BodegaFactory(activo=True)
    response = api_client.post(
        URL,
        _payload(tipo_comprobante=999999, bodega=bodega.id),
        format="json",
    )
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "TIPCOMP_003"


@pytest.mark.django_db
def test_create_rechaza_tipo_comprobante_inactivo(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(activo=False)
    bodega = BodegaFactory(activo=True)
    response = api_client.post(
        URL,
        _payload(tipo_comprobante=tipo.id, bodega=bodega.id),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TIPCOMP_007"


@pytest.mark.django_db
def test_create_rechaza_bodega_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    response = api_client.post(
        URL,
        _payload(tipo_comprobante=tipo.id, bodega=999999),
        format="json",
    )
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "BOD_003"


@pytest.mark.django_db
def test_create_rechaza_bodega_inactiva(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    bodega = BodegaFactory(activo=False)
    response = api_client.post(
        URL,
        _payload(tipo_comprobante=tipo.id, bodega=bodega.id),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "BOD_007"


@pytest.mark.parametrize("consecutivo", [-1, "abc", "10.5", 3.7])
@pytest.mark.django_db
def test_create_rechaza_consecutivo_invalido(api_client, admin, consecutivo):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    bodega = BodegaFactory(activo=True)
    response = api_client.post(
        URL,
        _payload(tipo_comprobante=tipo.id, bodega=bodega.id, consecutivo=consecutivo),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TPCPCON_006"


@pytest.mark.django_db
def test_create_rechaza_duplicado_tipo_y_bodega(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    bodega = BodegaFactory(activo=True)
    TipoComprobanteConsecutivoFactory(
        tipo_comprobante=tipo,
        bodega=bodega,
        consecutivo=1,
    )
    response = api_client.post(
        URL,
        _payload(tipo_comprobante=tipo.id, bodega=bodega.id, consecutivo=2),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TPCPCON_002"


@pytest.mark.django_db
def test_create_sin_permiso_servicio():
    user = UserFactory()
    tipo = TipoComprobanteFactory()
    bodega = BodegaFactory(activo=True)
    with pytest.raises(TipoComprobanteConsecutivoPermissionError) as exc:
        TipoComprobanteConsecutivoService.adicionar(
            user=user,
            payload={
                "tipo_comprobante": tipo.id,
                "bodega": bodega.id,
                "consecutivo": 0,
            },
        )
    assert exc.value.detail["errors"][0]["code"] == "TPCPCON_001"


@pytest.mark.django_db
def test_create_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    tipo = TipoComprobanteFactory()
    bodega = BodegaFactory(activo=True)
    before = TipoComprobanteConsecutivo.objects.count()
    response = api_client.post(
        URL,
        _payload(tipo_comprobante=tipo.id, bodega=bodega.id, consecutivo=1),
        format="json",
    )
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "TPCPCON_001"
    assert TipoComprobanteConsecutivo.objects.count() == before


@pytest.mark.django_db
def test_create_falla_validacion_no_persiste_ni_log(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    bodega = BodegaFactory(activo=True)
    TipoComprobanteConsecutivoFactory(tipo_comprobante=tipo, bodega=bodega)
    before_reg = TipoComprobanteConsecutivo.objects.count()
    before_log = LogEntry.objects.get_for_model(TipoComprobanteConsecutivo).count()

    response = api_client.post(
        URL,
        _payload(tipo_comprobante=tipo.id, bodega=bodega.id, consecutivo=5),
        format="json",
    )

    assert response.status_code == 400
    assert TipoComprobanteConsecutivo.objects.count() == before_reg
    assert (
        LogEntry.objects.get_for_model(TipoComprobanteConsecutivo).count() == before_log
    )
