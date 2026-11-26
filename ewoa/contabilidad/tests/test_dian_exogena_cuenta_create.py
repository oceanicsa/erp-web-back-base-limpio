"""Pruebas — adición de cuentas concepto información exógena DIAN (tenant ERP)."""

import pytest

from ewoa.audit.models import LogEntry
from ewoa.contabilidad.models.dian_exogena import DianExogenaCuentaContable
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory
from ewoa.contabilidad.tests.factories_dian_exogena import (
    DianExogenaConceptoFactory,
    DianExogenaCuentaContableFactory,
)
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/informacion-exogena/cuenta/"


def _payload(concepto_id, cuenta_id, **overrides):
    data = {
        "concepto": concepto_id,
        "cuenta_contable": cuenta_id,
        "modo_calculo_valor": "I",
    }
    data.update(overrides)
    return data


def _error_code(response):
    return response.data["errors"][0]["code"]


def _error_field(response):
    return response.data["errors"][0]["field"]


@pytest.mark.django_db
def test_adicion_exitosa_retorna_201(api_client, admin):
    api_client.force_authenticate(user=admin)
    concepto = DianExogenaConceptoFactory(
        descripcion="Pagos y abonos",
        activo=True,
    )
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="236501",
        descripcion="Retención en la fuente",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    before = DianExogenaCuentaContable.objects.count()

    response = api_client.post(
        URL,
        _payload(
            concepto.id,
            cuenta.id,
            modo_calculo_valor="DC",
        ),
        format="json",
    )

    assert response.status_code == 201
    assert response.data["message"] == "Cuenta Concepto registrada exitosamente"
    data = response.data["data"]
    assert data["concepto"] == concepto.id
    assert data["concepto_desc"] == "Pagos y abonos"
    assert data["cuenta_contable"] == cuenta.id
    assert data["cuenta_contable_cod"] == "236501"
    assert data["cuenta_contable_desc"] == "Retención en la fuente"
    assert data["columna_destino"] is None
    assert data["modo_calculo_valor"] == "DC"
    assert DianExogenaCuentaContable.objects.count() == before + 1


@pytest.mark.django_db
def test_adicion_sin_columna_destino(api_client, admin):
    api_client.force_authenticate(user=admin)
    concepto = DianExogenaConceptoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)

    response = api_client.post(URL, _payload(concepto.id, cuenta.id), format="json")

    assert response.status_code == 201
    assert response.data["data"]["columna_destino"] is None
    registro = DianExogenaCuentaContable.objects.get(pk=response.data["data"]["id"])
    assert registro.columna_destino is None


@pytest.mark.django_db
def test_adicion_columna_destino_vacia(api_client, admin):
    api_client.force_authenticate(user=admin)
    concepto = DianExogenaConceptoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)

    response = api_client.post(
        URL,
        _payload(concepto.id, cuenta.id, columna_destino=""),
        format="json",
    )

    assert response.status_code == 201
    assert response.data["data"]["columna_destino"] is None


@pytest.mark.django_db
@pytest.mark.parametrize("modo", ["I", "D", "C", "DC", "CD"])
def test_adicion_modos_calculo_validos(api_client, admin, modo):
    api_client.force_authenticate(user=admin)
    concepto = DianExogenaConceptoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable=f"23650{modo}",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )

    response = api_client.post(
        URL,
        _payload(concepto.id, cuenta.id, modo_calculo_valor=modo),
        format="json",
    )

    assert response.status_code == 201
    assert response.data["data"]["modo_calculo_valor"] == modo


@pytest.mark.django_db
def test_adicion_sin_permiso_exocue_001(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    concepto = DianExogenaConceptoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    before = DianExogenaCuentaContable.objects.count()

    response = api_client.post(URL, _payload(concepto.id, cuenta.id), format="json")

    assert response.status_code == 403
    assert _error_code(response) == "EXOCUE_001"
    assert DianExogenaCuentaContable.objects.count() == before


@pytest.mark.django_db
@pytest.mark.parametrize("campo", ["concepto", "cuenta_contable", "modo_calculo_valor"])
def test_campo_requerido_exocue_004(api_client, admin, campo):
    api_client.force_authenticate(user=admin)
    concepto = DianExogenaConceptoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    payload = _payload(concepto.id, cuenta.id)
    del payload[campo]

    response = api_client.post(URL, payload, format="json")

    assert response.status_code == 400
    assert _error_code(response) == "EXOCUE_004"
    assert _error_field(response) == campo


@pytest.mark.django_db
def test_modo_calculo_vacio_exocue_004(api_client, admin):
    api_client.force_authenticate(user=admin)
    concepto = DianExogenaConceptoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)

    response = api_client.post(
        URL,
        _payload(concepto.id, cuenta.id, modo_calculo_valor="   "),
        format="json",
    )

    assert response.status_code == 400
    assert _error_code(response) == "EXOCUE_004"
    assert _error_field(response) == "modo_calculo_valor"


@pytest.mark.django_db
def test_concepto_inexistente_exocon_003(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    before = DianExogenaCuentaContable.objects.count()

    response = api_client.post(URL, _payload(999999, cuenta.id), format="json")

    assert response.status_code == 404
    assert _error_code(response) == "EXOCON_003"
    assert DianExogenaCuentaContable.objects.count() == before


@pytest.mark.django_db
def test_concepto_inactivo_exocon_007(api_client, admin):
    api_client.force_authenticate(user=admin)
    concepto = DianExogenaConceptoFactory(activo=False)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    before = DianExogenaCuentaContable.objects.count()

    response = api_client.post(URL, _payload(concepto.id, cuenta.id), format="json")

    assert response.status_code == 400
    assert _error_code(response) == "EXOCON_007"
    assert DianExogenaCuentaContable.objects.count() == before


@pytest.mark.django_db
def test_cuenta_inexistente_puc_003(api_client, admin):
    api_client.force_authenticate(user=admin)
    concepto = DianExogenaConceptoFactory(activo=True)
    before = DianExogenaCuentaContable.objects.count()

    response = api_client.post(URL, _payload(concepto.id, 999999), format="json")

    assert response.status_code == 404
    assert _error_code(response) == "PUC_003"
    assert DianExogenaCuentaContable.objects.count() == before


@pytest.mark.django_db
def test_cuenta_inactiva_puc_007(api_client, admin):
    api_client.force_authenticate(user=admin)
    concepto = DianExogenaConceptoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=False,
    )
    before = DianExogenaCuentaContable.objects.count()

    response = api_client.post(URL, _payload(concepto.id, cuenta.id), format="json")

    assert response.status_code == 400
    assert _error_code(response) == "PUC_007"
    assert DianExogenaCuentaContable.objects.count() == before


@pytest.mark.django_db
def test_cuenta_duplicada_exocue_002(api_client, admin):
    api_client.force_authenticate(user=admin)
    concepto = DianExogenaConceptoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    DianExogenaCuentaContableFactory(concepto=concepto, cuenta_contable=cuenta)
    before = DianExogenaCuentaContable.objects.count()

    response = api_client.post(URL, _payload(concepto.id, cuenta.id), format="json")

    assert response.status_code == 400
    assert _error_code(response) == "EXOCUE_002"
    assert DianExogenaCuentaContable.objects.count() == before


@pytest.mark.django_db
def test_columna_destino_invalida_exocue_005(api_client, admin):
    from ewoa.contabilidad.tests.factories_dian_exogena import (
        DianExogenaColumnaDestinoFactory,
        DianExogenaFormatoFactory,
    )

    api_client.force_authenticate(user=admin)
    formato = DianExogenaFormatoFactory(formato=1001)
    DianExogenaColumnaDestinoFactory(formato=formato, columna="M")
    concepto = DianExogenaConceptoFactory(formato=formato, activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    before = DianExogenaCuentaContable.objects.count()

    response = api_client.post(
        URL,
        _payload(concepto.id, cuenta.id, columna_destino="ZZ"),
        format="json",
    )

    assert response.status_code == 400
    assert _error_code(response) == "EXOCUE_005"
    assert _error_field(response) == "columna_destino"
    assert DianExogenaCuentaContable.objects.count() == before


@pytest.mark.django_db
def test_modo_calculo_invalido_exocue_004(api_client, admin):
    api_client.force_authenticate(user=admin)
    concepto = DianExogenaConceptoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    before = DianExogenaCuentaContable.objects.count()

    response = api_client.post(
        URL,
        _payload(concepto.id, cuenta.id, modo_calculo_valor="X"),
        format="json",
    )

    assert response.status_code == 400
    assert _error_code(response) == "EXOCUE_004"
    assert _error_field(response) == "modo_calculo_valor"
    assert DianExogenaCuentaContable.objects.count() == before


@pytest.mark.django_db
@pytest.mark.auditlog
def test_adicion_exitosa_registra_auditoria(api_client, admin):
    api_client.force_authenticate(user=admin)
    concepto = DianExogenaConceptoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    before = LogEntry.objects.count()

    response = api_client.post(URL, _payload(concepto.id, cuenta.id), format="json")

    assert response.status_code == 201
    assert LogEntry.objects.count() == before + 1
