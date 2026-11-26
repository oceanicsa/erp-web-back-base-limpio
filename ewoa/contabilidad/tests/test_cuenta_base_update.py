from decimal import Decimal

import pytest

from ewoa.contabilidad.models.cuenta_base_retencion import (
    TipoCuentaBaseRetencionChoices,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import (
    CuentaBaseRetencionFactory,
    PlanDeCuentasFactory,
)
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/cuenta-base/"


def _payload(cuenta_id, **overrides):
    data = {
        "cuenta_contable": cuenta_id,
        "tipo": TipoCuentaBaseRetencionChoices.RETENCION_FUENTE,
        "fecha": "2026-03-10",
        "base": "2000000",
        "porcentaje": "4.5",
    }
    data.update(overrides)
    return data


def _error_code(response):
    return response.data["errors"][0]["code"]


@pytest.fixture
def cuenta_detalle():
    return PlanDeCuentasFactory(
        cuenta_contable="2365",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )


@pytest.mark.django_db
def test_modificacion_exitosa_retorna_200(api_client, admin, cuenta_detalle):
    api_client.force_authenticate(user=admin)
    registro = CuentaBaseRetencionFactory(cuenta_contable=cuenta_detalle)

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(cuenta_detalle.id),
        format="json",
    )

    assert response.status_code == 200
    assert response.data["message"] == "Cuenta con base actualizado exitosamente"
    assert Decimal(str(response.data["data"]["base"])) == Decimal("2000000")


@pytest.mark.django_db
def test_modificacion_sin_permiso_ctabase_001(api_client, cuenta_detalle):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    registro = CuentaBaseRetencionFactory(cuenta_contable=cuenta_detalle)

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(cuenta_detalle.id),
        format="json",
    )

    assert response.status_code == 403
    assert _error_code(response) == "CTABASE_001"


@pytest.mark.django_db
def test_modificacion_no_existente_ctabase_003(api_client, admin, cuenta_detalle):
    api_client.force_authenticate(user=admin)
    response = api_client.put(
        f"{URL}999999/",
        _payload(cuenta_detalle.id),
        format="json",
    )
    assert response.status_code == 404
    assert _error_code(response) == "CTABASE_003"


@pytest.mark.django_db
def test_modificacion_cuenta_contable_duplicada_ctabase_002(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta_a = PlanDeCuentasFactory(
        cuenta_contable="2365",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_b = PlanDeCuentasFactory(
        cuenta_contable="2368",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    registro_a = CuentaBaseRetencionFactory(cuenta_contable=cuenta_a)
    CuentaBaseRetencionFactory(cuenta_contable=cuenta_b)

    response = api_client.put(
        f"{URL}{registro_a.id}/",
        _payload(cuenta_b.id),
        format="json",
    )

    assert response.status_code == 400
    assert _error_code(response) == "CTABASE_002"
