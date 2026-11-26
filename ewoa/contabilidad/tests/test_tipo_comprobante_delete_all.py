import pytest

from ewoa.contabilidad.errors import TipoComprobantePermissionError
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.contabilidad.services.tipo_comprobante_service import TipoComprobanteService
from ewoa.contabilidad.tests.factories import TipoComprobanteFactory
from ewoa.users.tests.factories import UserFactory

URL_DELETE_ALL = "/api/contabilidad/tipos-comprobantes/delete-all/"


@pytest.mark.django_db
def test_delete_all_elimina_todos_sin_movimientos(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.tipo_comprobante_service._tiene_movimientos_asociados",
        lambda _tipo: False,
    )
    api_client.force_authenticate(user=admin)
    TipoComprobanteFactory(codigo="FV", descripcion="Factura venta")
    TipoComprobanteFactory(codigo="NC", descripcion="Nota crédito")
    TipoComprobanteFactory(codigo="ND", descripcion="Nota débito")

    response = api_client.post(URL_DELETE_ALL, {}, format="json")

    assert response.status_code == 200
    assert (
        response.data["message"]
        == "Tipos de documento contabilidad eliminados exitosamente"
    )
    assert response.data["data"]["eliminados"] == 3
    assert response.data["data"]["no_eliminados"] == 0
    assert TipoComprobante.objects.count() == 0


@pytest.mark.django_db
def test_delete_all_conserva_en_uso(api_client, admin, monkeypatch):
    def _movimientos(tipo):
        return tipo.codigo == "FV"

    monkeypatch.setattr(
        "ewoa.contabilidad.services.tipo_comprobante_service._tiene_movimientos_asociados",
        _movimientos,
    )
    api_client.force_authenticate(user=admin)
    en_uso = TipoComprobanteFactory(codigo="FV", descripcion="Factura venta")
    TipoComprobanteFactory(codigo="NC", descripcion="Nota crédito")
    TipoComprobanteFactory(codigo="ND", descripcion="Nota débito")

    response = api_client.post(URL_DELETE_ALL, {}, format="json")

    assert response.status_code == 200
    assert response.data["data"]["eliminados"] == 2
    assert response.data["data"]["no_eliminados"] == 1
    assert TipoComprobante.objects.count() == 1
    assert TipoComprobante.objects.filter(pk=en_uso.pk).exists()
    assert TipoComprobante.objects.get(pk=en_uso.pk).codigo == "FV"


@pytest.mark.django_db
def test_delete_all_sin_registros_retorna_cero(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL_DELETE_ALL, {}, format="json")
    assert response.status_code == 200
    assert (
        response.data["message"]
        == "Tipos de documento contabilidad eliminados exitosamente"
    )
    assert response.data["data"]["eliminados"] == 0
    assert response.data["data"]["no_eliminados"] == 0


@pytest.mark.django_db
def test_delete_all_sin_permiso_servicio():
    user = UserFactory()
    TipoComprobanteFactory()
    with pytest.raises(TipoComprobantePermissionError) as exc:
        TipoComprobanteService.eliminar_todos(user=user)
    assert exc.value.detail["errors"][0]["code"] == "TIPCOMP_001"


@pytest.mark.django_db
def test_delete_all_sin_permiso_api(api_client, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.tipo_comprobante_service._tiene_movimientos_asociados",
        lambda _tipo: False,
    )
    user = UserFactory()
    api_client.force_authenticate(user=user)
    TipoComprobanteFactory()
    response = api_client.post(URL_DELETE_ALL, {}, format="json")
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "TIPCOMP_001"
    assert TipoComprobante.objects.count() == 1
