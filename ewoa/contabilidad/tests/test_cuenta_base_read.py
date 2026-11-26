from decimal import Decimal

import pytest

from ewoa.contabilidad.errors import CuentaBasePermissionError
from ewoa.contabilidad.models.cuenta_base_retencion import (
    TipoCuentaBaseRetencionChoices,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.services.cuenta_base_service import CuentaBaseRetencionService
from ewoa.contabilidad.tests.factories import (
    CuentaBaseRetencionFactory,
    PlanDeCuentasFactory,
)
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/cuenta-base/"


@pytest.mark.django_db
def test_list_retorna_200_y_mensaje(api_client, admin):
    api_client.force_authenticate(user=admin)
    CuentaBaseRetencionFactory()
    response = api_client.get(URL)
    assert response.status_code == 200
    assert response.data["message"] == "Cuentas con base"
    assert isinstance(response.data["data"], list)
    assert len(response.data["data"]) == 1


@pytest.mark.django_db
def test_list_sin_permiso_servicio():
    user = UserFactory()
    with pytest.raises(CuentaBasePermissionError) as exc:
        CuentaBaseRetencionService.listar(user=user)
    assert exc.value.detail["errors"][0]["code"] == "CTABASE_001"


@pytest.mark.django_db
def test_list_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    CuentaBaseRetencionFactory()
    response = api_client.get(URL)
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "CTABASE_001"


@pytest.mark.django_db
def test_list_vacio(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(URL)
    assert response.status_code == 200
    assert response.data["data"] == []


@pytest.mark.django_db
def test_list_incluye_campos_esperados(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="2365",
        descripcion="Retención fuente",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    registro = CuentaBaseRetencionFactory(
        cuenta_contable=cuenta,
        tipo=TipoCuentaBaseRetencionChoices.RETENCION_FUENTE,
        fecha="2026-03-10",
        monto_minimo=Decimal("1000000"),
        porcentaje=Decimal("2.5"),
    )
    response = api_client.get(URL)
    item = response.data["data"][0]
    assert item["id"] == registro.id
    assert item["cuenta_contable"] == cuenta.id
    assert item["cuenta_contable_cod"] == "2365"
    assert item["cuenta_contable_desc"] == "Retención fuente"
    assert item["tipo"] == TipoCuentaBaseRetencionChoices.RETENCION_FUENTE
    assert item["tipo_desc"] == "Retención en la fuente"
    assert item["fecha"] == "2026-03-10"
    assert Decimal(str(item["base"])) == Decimal("1000000")
    assert Decimal(str(item["porcentaje"])) == Decimal("2.5")
    assert item["created_at"]
    assert item["updated_at"]


@pytest.mark.django_db
def test_retrieve_retorna_200_y_mensaje(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = CuentaBaseRetencionFactory()
    response = api_client.get(f"{URL}{registro.id}/")
    assert response.status_code == 200
    assert response.data["message"] == "Cuenta con base"
    assert response.data["data"]["id"] == registro.id


@pytest.mark.django_db
def test_retrieve_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    registro = CuentaBaseRetencionFactory()
    response = api_client.get(f"{URL}{registro.id}/")
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "CTABASE_001"


@pytest.mark.django_db
def test_retrieve_id_inexistente_ctabase_003(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(f"{URL}999999/")
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "CTABASE_003"
