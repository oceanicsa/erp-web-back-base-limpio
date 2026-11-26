from uuid import uuid4

import pytest

from ewoa.contabilidad.errors import CierreContablePermissionError
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.tipo_comprobante import ClaseDocumentoComprobanteChoices
from ewoa.contabilidad.services.cierre_contable_service import CierreContableService
from ewoa.contabilidad.tests.factories import (
    PlanDeCuentasFactory,
    TipoComprobanteFactory,
)
from ewoa.contabilidad.tests.test_cierre_contable_create import (
    URL,
    _crear_tercero,
    _error_code,
    _payload,
)
from ewoa.core.tests.factories import CentroDeCostoFactory
from ewoa.users.tests.factories import UserFactory

URL_LIST = URL


def _crear_cierre_via_servicio(admin, **overrides):
    cuenta_cierre = PlanDeCuentasFactory(
        cuenta_contable=f"59{uuid4().hex[:8]}",
        descripcion="Cuenta cierre base",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_a = PlanDeCuentasFactory(
        cuenta_contable=f"41{uuid4().hex[:8]}",
        descripcion="Cuenta A",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_b = PlanDeCuentasFactory(
        cuenta_contable=f"42{uuid4().hex[:8]}",
        descripcion="Cuenta B",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    payload = _payload(
        descripcion=overrides.pop("descripcion", "Cierre original"),
        cuenta_contable_cierre=cuenta_cierre.id,
        cuentas_contables_cerrar=overrides.pop(
            "cuentas_contables_cerrar",
            [cuenta_a.id, cuenta_b.id],
        ),
        **overrides,
    )
    cierre = CierreContableService.adicionar(
        user=admin,
        payload=payload,
        validar_permiso=False,
    )
    return cierre, cuenta_cierre, cuenta_a, cuenta_b


@pytest.mark.django_db
def test_list_retorna_200_y_mensaje(api_client, admin):
    api_client.force_authenticate(user=admin)
    _crear_cierre_via_servicio(admin, descripcion="Cierre ingresos")

    response = api_client.get(URL_LIST)

    assert response.status_code == 200
    assert response.data["message"] == "Cierres contables"
    assert isinstance(response.data["data"], list)
    assert len(response.data["data"]) == 1


@pytest.mark.django_db
def test_list_vacio(api_client, admin):
    api_client.force_authenticate(user=admin)

    response = api_client.get(URL_LIST)

    assert response.status_code == 200
    assert response.data["message"] == "Cierres contables"
    assert response.data["data"] == []


@pytest.mark.django_db
def test_list_ordenado_por_descripcion(api_client, admin):
    api_client.force_authenticate(user=admin)
    _crear_cierre_via_servicio(admin, descripcion="Z Cierre final")
    _crear_cierre_via_servicio(admin, descripcion="A Cierre inicial")

    response = api_client.get(URL_LIST)

    assert response.status_code == 200
    descripciones = [item["descripcion"] for item in response.data["data"]]
    assert descripciones == ["A Cierre inicial", "Z Cierre final"]


@pytest.mark.django_db
def test_list_incluye_campos_esperados(api_client, admin):
    api_client.force_authenticate(user=admin)
    tercero = _crear_tercero(descripcion="Cliente cierre", activo=True)
    centro = CentroDeCostoFactory(descripcion="Centro principal", activo=True)
    tipo = TipoComprobanteFactory(
        codigo="CIE",
        descripcion="Cierre anual",
        clase_documento=ClaseDocumentoComprobanteChoices.CIERRE_ANIO,
        activo=True,
    )
    cierre, cuenta_cierre, cuenta_a, cuenta_b = _crear_cierre_via_servicio(
        admin,
        descripcion="Cierre completo",
        tercero_cierre=tercero.id,
        centro_costo_cierre=centro.id,
        tipo_comprobante_cierre=tipo.id,
    )

    response = api_client.get(URL_LIST)

    assert response.status_code == 200
    item = response.data["data"][0]
    assert item["id"] == cierre.id
    assert item["descripcion"] == "Cierre completo"
    assert item["cuenta_contable_cierre"] == cuenta_cierre.id
    assert item["cuenta_contable_cierre_cuenta"] == cuenta_cierre.cuenta_contable
    assert item["cuenta_contable_cierre_desc"] == cuenta_cierre.descripcion
    assert item["tercero_cierre"] == tercero.id
    assert item["tercero_cierre_desc"] == "Cliente cierre"
    assert item["centro_costo_cierre"] == centro.id
    assert item["centro_costo_cierre_desc"] == "Centro principal"
    assert item["tipo_comprobante_cierre"] == tipo.id
    assert item["tipo_comprobante_cierre_cod"] == "CIE"
    assert item["tipo_comprobante_cierre_desc"] == "Cierre anual"
    assert item["activo"] is True
    assert item["created_at"]
    assert item["updated_at"]
    assert len(item["cuentas_contables_cerrar"]) == 2
    cuentas_ids = {
        cuenta["cuenta_contable_cerrar"] for cuenta in item["cuentas_contables_cerrar"]
    }
    assert cuentas_ids == {cuenta_a.id, cuenta_b.id}
    for cuenta in item["cuentas_contables_cerrar"]:
        assert cuenta["cuenta_contable_cerrar_cuenta"]
        assert cuenta["cuenta_contable_cerrar_desc"]


@pytest.mark.django_db
def test_list_sin_permiso_servicio():
    user = UserFactory()
    with pytest.raises(CierreContablePermissionError) as exc:
        CierreContableService.listar(user=user)
    assert exc.value.detail["errors"][0]["code"] == "CIECON_001"


@pytest.mark.django_db
def test_list_sin_permiso_api(api_client, admin):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    _crear_cierre_via_servicio(admin)

    response = api_client.get(URL_LIST)

    assert response.status_code == 403
    assert _error_code(response) == "CIECON_001"


@pytest.mark.django_db
def test_retrieve_retorna_200_y_mensaje(api_client, admin):
    api_client.force_authenticate(user=admin)
    cierre, _, _, _ = _crear_cierre_via_servicio(admin, descripcion="Cierre detalle")

    response = api_client.get(f"{URL_LIST}{cierre.id}/")

    assert response.status_code == 200
    assert response.data["message"] == "Cierre contable"
    assert response.data["data"]["id"] == cierre.id
    assert response.data["data"]["descripcion"] == "Cierre detalle"


@pytest.mark.django_db
def test_retrieve_incluye_campos_esperados(api_client, admin):
    api_client.force_authenticate(user=admin)
    tercero = _crear_tercero(descripcion="Cliente cierre", activo=True)
    centro = CentroDeCostoFactory(descripcion="Centro principal", activo=True)
    tipo = TipoComprobanteFactory(
        codigo="CIE",
        descripcion="Cierre anual",
        clase_documento=ClaseDocumentoComprobanteChoices.CIERRE_ANIO,
        activo=True,
    )
    cierre, cuenta_cierre, cuenta_a, cuenta_b = _crear_cierre_via_servicio(
        admin,
        descripcion="Cierre completo",
        tercero_cierre=tercero.id,
        centro_costo_cierre=centro.id,
        tipo_comprobante_cierre=tipo.id,
    )

    response = api_client.get(f"{URL_LIST}{cierre.id}/")

    assert response.status_code == 200
    item = response.data["data"]
    assert item["id"] == cierre.id
    assert item["descripcion"] == "Cierre completo"
    assert item["cuenta_contable_cierre"] == cuenta_cierre.id
    assert item["cuenta_contable_cierre_cuenta"] == cuenta_cierre.cuenta_contable
    assert item["cuenta_contable_cierre_desc"] == cuenta_cierre.descripcion
    assert item["tercero_cierre"] == tercero.id
    assert item["tercero_cierre_desc"] == "Cliente cierre"
    assert item["centro_costo_cierre"] == centro.id
    assert item["centro_costo_cierre_desc"] == "Centro principal"
    assert item["tipo_comprobante_cierre"] == tipo.id
    assert item["tipo_comprobante_cierre_cod"] == "CIE"
    assert item["tipo_comprobante_cierre_desc"] == "Cierre anual"
    assert item["activo"] is True
    assert item["created_at"]
    assert item["updated_at"]
    assert len(item["cuentas_contables_cerrar"]) == 2
    cuentas_ids = {
        cuenta["cuenta_contable_cerrar"] for cuenta in item["cuentas_contables_cerrar"]
    }
    assert cuentas_ids == {cuenta_a.id, cuenta_b.id}


@pytest.mark.django_db
def test_retrieve_id_inexistente_ciocon_003(api_client, admin):
    api_client.force_authenticate(user=admin)

    response = api_client.get(f"{URL_LIST}999999/")

    assert response.status_code == 404
    assert _error_code(response) == "CIECON_003"


@pytest.mark.django_db
def test_retrieve_sin_permiso_servicio(admin):
    cierre, _, _, _ = _crear_cierre_via_servicio(admin)
    user = UserFactory()
    with pytest.raises(CierreContablePermissionError) as exc:
        CierreContableService.obtener(user=user, registro_id=cierre.id)
    assert exc.value.detail["errors"][0]["code"] == "CIECON_001"


@pytest.mark.django_db
def test_retrieve_sin_permiso_api(api_client, admin):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    cierre, _, _, _ = _crear_cierre_via_servicio(admin)

    response = api_client.get(f"{URL_LIST}{cierre.id}/")

    assert response.status_code == 403
    assert _error_code(response) == "CIECON_001"
