from decimal import Decimal

import pytest

from ewoa.contabilidad.models.cuenta_base_retencion import (
    CuentaBaseRetencion,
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
        "base": "1500000.50",
        "porcentaje": "3.5",
    }
    data.update(overrides)
    return data


def _error_code(response):
    return response.data["errors"][0]["code"]


def _error_field(response):
    return response.data["errors"][0]["field"]


@pytest.fixture
def cuenta_detalle():
    return PlanDeCuentasFactory(
        cuenta_contable="2365",
        descripcion="Retención fuente",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )


@pytest.mark.django_db
def test_adicion_exitosa_retorna_201(api_client, admin, cuenta_detalle):
    api_client.force_authenticate(user=admin)
    before = CuentaBaseRetencion.objects.count()

    response = api_client.post(URL, _payload(cuenta_detalle.id), format="json")

    assert response.status_code == 201
    assert response.data["message"] == "Cuenta con base registrado exitosamente"
    data = response.data["data"]
    assert data["cuenta_contable"] == cuenta_detalle.id
    assert data["cuenta_contable_cod"] == "2365"
    assert data["tipo"] == TipoCuentaBaseRetencionChoices.RETENCION_FUENTE
    assert Decimal(str(data["base"])) == Decimal("1500000.50")
    assert CuentaBaseRetencion.objects.count() == before + 1


@pytest.mark.django_db
def test_adicion_sin_permiso_ctabase_001(api_client, cuenta_detalle):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    before = CuentaBaseRetencion.objects.count()

    response = api_client.post(URL, _payload(cuenta_detalle.id), format="json")

    assert response.status_code == 403
    assert _error_code(response) == "CTABASE_001"
    assert CuentaBaseRetencion.objects.count() == before


@pytest.mark.django_db
def test_cuenta_contable_no_existente_puc_003(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL, _payload(999999), format="json")
    assert response.status_code == 404
    assert _error_code(response) == "PUC_003"


@pytest.mark.django_db
def test_cuenta_contable_inactiva_puc_007(api_client, admin):
    cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=False,
    )
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL, _payload(cuenta.id), format="json")
    assert response.status_code == 400
    assert _error_code(response) == "PUC_007"


@pytest.mark.django_db
def test_cuenta_contable_mayor_puc_020(api_client, admin):
    cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        activo=True,
    )
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL, _payload(cuenta.id), format="json")
    assert response.status_code == 400
    assert _error_code(response) == "PUC_020"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "campo",
    ["cuenta_contable", "tipo", "fecha", "base", "porcentaje"],
)
def test_campo_requerido_ctabase_004(api_client, admin, cuenta_detalle, campo):
    api_client.force_authenticate(user=admin)
    payload = _payload(cuenta_detalle.id)
    del payload[campo]

    response = api_client.post(URL, payload, format="json")

    assert response.status_code == 400
    assert _error_code(response) == "CTABASE_004"
    assert _error_field(response) == campo


@pytest.mark.django_db
def test_tipo_fuera_de_rango_ctabase_006(api_client, admin, cuenta_detalle):
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL,
        _payload(cuenta_detalle.id, tipo=5),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "CTABASE_006"


@pytest.mark.django_db
@pytest.mark.parametrize("porcentaje", ["0", "-1"])
def test_porcentaje_invalido_ctabase_006(api_client, admin, cuenta_detalle, porcentaje):
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL,
        _payload(cuenta_detalle.id, porcentaje=porcentaje),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "CTABASE_006"


@pytest.mark.django_db
def test_cuenta_contable_duplicada_ctabase_002(api_client, admin, cuenta_detalle):
    api_client.force_authenticate(user=admin)
    CuentaBaseRetencionFactory(
        cuenta_contable=cuenta_detalle,
        tipo=TipoCuentaBaseRetencionChoices.RETEIVA,
        fecha="2026-01-01",
    )
    before = CuentaBaseRetencion.objects.count()

    response = api_client.post(URL, _payload(cuenta_detalle.id), format="json")

    assert response.status_code == 400
    assert _error_code(response) == "CTABASE_002"
    assert CuentaBaseRetencion.objects.count() == before
