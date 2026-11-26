"""Tests — borrador de impuestos, parametrización (Fase 1, HU-BI-001).

Ver documentación: ``docs/api-borrador-impuestos.md``.
"""

from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model

from ewoa.contabilidad.models.borrador_impuesto import BorradorImpuestoCasilla
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.services.borrador_impuesto_constants import (
    TipoImpuestoBorradorChoices,
)
from ewoa.contabilidad.services.borrador_impuesto_formula_evaluator import (
    evaluar_formula_parametrizacion,
)
from ewoa.contabilidad.services.borrador_impuesto_formula_validator import (
    validar_formula_parametrizacion,
)
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory
from ewoa.users.tests.factories import UserFactory

User = get_user_model()

URL_TIPOS = "/api/contabilidad/borrador-impuestos/tipos/"
URL_CASILLAS = "/api/contabilidad/borrador-impuestos/casillas/"
URL_PARAM = "/api/contabilidad/borrador-impuestos/parametrizacion/"


@pytest.mark.django_db
def test_listar_tipos_impuesto_admin(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(URL_TIPOS)
    assert response.status_code == 200
    tipos = {t["tipo_impuesto"] for t in response.data["data"]}
    assert tipos == {
        TipoImpuestoBorradorChoices.IVA,
        TipoImpuestoBorradorChoices.RETENCION,
        TipoImpuestoBorradorChoices.ICA,
    }


@pytest.mark.django_db
def test_listar_tipos_sin_permiso(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    response = api_client.get(URL_TIPOS)
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "BIMP_001"


@pytest.mark.django_db
def test_listar_casillas_iva_tras_seed(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(
        URL_CASILLAS, {"tipo_impuesto": TipoImpuestoBorradorChoices.IVA}
    )
    assert response.status_code == 200
    data = response.data["data"]
    assert data["formulario_dian"] == "300"
    assert data["total"] > 0
    casilla_27 = next(c for c in data["casillas"] if c["numero_casilla"] == "27")
    assert casilla_27["es_parametrizable"] is True
    assert casilla_27["formula"] == ""


@pytest.mark.django_db
def test_guardar_parametrizacion_formula_valida(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta_a = PlanDeCuentasFactory(
        cuenta_contable="240810",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    PlanDeCuentasFactory(
        cuenta_contable="413501",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    casilla = BorradorImpuestoCasilla.objects.filter(
        tipo_impuesto=TipoImpuestoBorradorChoices.IVA,
        numero_casilla="27",
    ).first()
    assert casilla is not None

    response = api_client.put(
        URL_PARAM,
        {
            "tipo_impuesto": TipoImpuestoBorradorChoices.IVA,
            "parametrizaciones": [
                {
                    "casilla_id": casilla.id,
                    "formula": f"{cuenta_a.cuenta_contable}+413501",
                }
            ],
        },
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["guardadas"] == 1

    casilla.refresh_from_db()
    assert casilla.parametrizacion.formula == "240810+413501"


@pytest.mark.django_db
def test_guardar_rechaza_cuenta_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    casilla = BorradorImpuestoCasilla.objects.filter(
        tipo_impuesto=TipoImpuestoBorradorChoices.IVA,
        numero_casilla="28",
    ).first()
    response = api_client.put(
        URL_PARAM,
        {
            "tipo_impuesto": TipoImpuestoBorradorChoices.IVA,
            "parametrizaciones": [{"casilla_id": casilla.id, "formula": "@99999999"}],
        },
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "BIMP_005"
    assert int(response.data["errors"][0]["casilla_id"]) == casilla.id


@pytest.mark.django_db
def test_validar_formula_cifra_larga_sin_puc():
    assert validar_formula_parametrizacion("99999999") == "99999999"


@pytest.mark.django_db
def test_validar_formula_at_cuenta_mas_uno():
    PlanDeCuentasFactory(
        cuenta_contable="1110",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    assert validar_formula_parametrizacion("@1110+1") == "@1110+1"
    assert evaluar_formula_parametrizacion(
        "@1110+1",
        {"1110": Decimal("100")},
    ) == Decimal("101.00")


@pytest.mark.django_db
def test_validar_formula_unicode_at_y_mas():
    PlanDeCuentasFactory(
        cuenta_contable="1110",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    assert validar_formula_parametrizacion("＠1110＋1") == "@1110+1"


@pytest.mark.django_db
def test_validar_formula_cuenta_mas_cifra_literal():
    PlanDeCuentasFactory(
        cuenta_contable="1100",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    assert validar_formula_parametrizacion("1100+2000") == "1100+2000"
    assert validar_formula_parametrizacion("@1100+2000") == "@1100+2000"


@pytest.mark.django_db
def test_evaluar_formula_cuenta_mas_cifra_literal():
    PlanDeCuentasFactory(
        cuenta_contable="1100",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    saldos = {"1100": Decimal("10000")}
    assert evaluar_formula_parametrizacion("1100+2000", saldos) == Decimal("12000.00")
    assert evaluar_formula_parametrizacion("@1100+2000", saldos) == Decimal("12000.00")


@pytest.mark.django_db
def test_guardar_parametrizacion_formula_cuenta_mas_cifra(api_client, admin):
    api_client.force_authenticate(user=admin)
    PlanDeCuentasFactory(
        cuenta_contable="1100",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    casilla = BorradorImpuestoCasilla.objects.filter(
        tipo_impuesto=TipoImpuestoBorradorChoices.IVA,
        numero_casilla="31",
    ).first()
    assert casilla is not None

    response = api_client.put(
        URL_PARAM,
        {
            "tipo_impuesto": TipoImpuestoBorradorChoices.IVA,
            "parametrizaciones": [{"casilla_id": casilla.id, "formula": "1100+2000"}],
        },
        format="json",
    )
    assert response.status_code == 200
    casilla.refresh_from_db()
    assert casilla.parametrizacion.formula == "1100+2000"


@pytest.mark.django_db
def test_guardar_rechaza_casilla_calculada_dian(api_client, admin):
    api_client.force_authenticate(user=admin)
    PlanDeCuentasFactory(cuenta_contable="413501", activo=True)
    casilla = BorradorImpuestoCasilla.objects.filter(
        tipo_impuesto=TipoImpuestoBorradorChoices.IVA,
        numero_casilla="41",
        es_parametrizable=False,
    ).first()
    assert casilla is not None
    response = api_client.put(
        URL_PARAM,
        {
            "tipo_impuesto": TipoImpuestoBorradorChoices.IVA,
            "parametrizaciones": [{"casilla_id": casilla.id, "formula": "413501"}],
        },
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "BIMP_006"


@pytest.mark.django_db
def test_validar_formula_aritmetica_literal():
    assert validar_formula_parametrizacion("5+5") == "5+5"
    assert validar_formula_parametrizacion("10-3") == "10-3"
    assert validar_formula_parametrizacion("4*2.5") == "4*2.5"
    assert validar_formula_parametrizacion("20/4") == "20/4"
    assert validar_formula_parametrizacion("27×0.19") == "27*0.19"


@pytest.mark.django_db
def test_guardar_parametrizacion_formula_aritmetica_literal(api_client, admin):
    api_client.force_authenticate(user=admin)
    casilla = BorradorImpuestoCasilla.objects.filter(
        tipo_impuesto=TipoImpuestoBorradorChoices.IVA,
        numero_casilla="29",
    ).first()
    assert casilla is not None

    response = api_client.put(
        URL_PARAM,
        {
            "tipo_impuesto": TipoImpuestoBorradorChoices.IVA,
            "parametrizaciones": [{"casilla_id": casilla.id, "formula": "5+5"}],
        },
        format="json",
    )
    assert response.status_code == 200
    casilla.refresh_from_db()
    assert casilla.parametrizacion.formula == "5+5"
