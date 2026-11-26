"""
Tests — borrador de impuestos, previsualización (Fase 2, HU-BI-001).
"""

from decimal import Decimal

import pytest

from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.models.borrador_impuesto import (
    BorradorImpuestoCasilla,
    BorradorImpuestoDeclaracion,
    BorradorImpuestoParametrizacion,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.services.borrador_impuesto_constants import (
    EstadoBorradorImpuestoDeclaracionChoices,
    TipoImpuestoBorradorChoices,
)
from ewoa.contabilidad.services.borrador_impuesto_formula_evaluator import (
    evaluar_formula_parametrizacion,
)
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory, SaldoContableFactory

URL_CALCULAR = "/api/contabilidad/borrador-impuestos/preview/calcular/"
URL_PREVIEW = "/api/contabilidad/borrador-impuestos/preview/"
URL_VALORES = "/api/contabilidad/borrador-impuestos/preview/valores/"
URL_INFORME = "/api/contabilidad/borrador-impuestos/preview/informe/"


@pytest.fixture
def periodo_iva():
    return PeriodoFactory(anio=2024, mes=3)


@pytest.fixture
def payload_periodo_iva(periodo_iva):
    return {
        "tipo_impuesto": TipoImpuestoBorradorChoices.IVA,
        "anio": periodo_iva.anio,
        "mes": periodo_iva.mes,
    }


@pytest.mark.django_db
def test_evaluar_formula_con_saldos():
    saldos = {"413501": Decimal("1000"), "240810": Decimal("250.50")}
    resultado = evaluar_formula_parametrizacion("413501+240810", saldos)
    assert resultado == Decimal("1250.50")


@pytest.mark.django_db
def test_evaluar_formula_aritmetica_literal():
    assert evaluar_formula_parametrizacion("5+5", {}) == Decimal("10.00")
    assert evaluar_formula_parametrizacion("10-3", {}) == Decimal("7.00")
    assert evaluar_formula_parametrizacion("4*2.5", {}) == Decimal("10.00")
    assert evaluar_formula_parametrizacion("20/4", {}) == Decimal("5.00")
    assert evaluar_formula_parametrizacion("27*0.19", {}) == Decimal("5.13")


@pytest.mark.django_db
def test_calcular_preview_con_formula_literal(
    api_client, admin, periodo_iva, payload_periodo_iva
):
    api_client.force_authenticate(user=admin)
    casilla = BorradorImpuestoCasilla.objects.filter(
        tipo_impuesto=TipoImpuestoBorradorChoices.IVA,
        numero_casilla="30",
    ).first()
    assert casilla is not None
    BorradorImpuestoParametrizacion.objects.create(casilla=casilla, formula="5+5")

    response = api_client.post(URL_CALCULAR, payload_periodo_iva, format="json")
    assert response.status_code == 200
    casilla_preview = next(
        c for c in response.data["data"]["casillas"] if c["numero_casilla"] == "30"
    )
    assert casilla_preview["valor_calculado"] == 10.0


@pytest.mark.django_db
def test_calcular_preview_con_formula(
    api_client, admin, periodo_iva, payload_periodo_iva
):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="413501",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    SaldoContableFactory(
        anio=periodo_iva.anio,
        mes=periodo_iva.mes,
        cuenta_contable=cuenta,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("1000"),
        total_creditos=Decimal("0"),
    )
    casilla = BorradorImpuestoCasilla.objects.filter(
        tipo_impuesto=TipoImpuestoBorradorChoices.IVA,
        numero_casilla="27",
    ).first()
    BorradorImpuestoParametrizacion.objects.create(
        casilla=casilla,
        formula="413501",
    )

    response = api_client.post(URL_CALCULAR, payload_periodo_iva, format="json")
    assert response.status_code == 200
    data = response.data["data"]
    assert data["estado"] == EstadoBorradorImpuestoDeclaracionChoices.BORRADOR
    fila_27 = next(c for c in data["casillas"] if c["numero_casilla"] == "27")
    assert fila_27["valor_calculado"] == 1000.0
    assert fila_27["valor_efectivo"] == 1000.0


@pytest.mark.django_db
def test_valor_manual_prioriza_sobre_calculado(
    api_client, admin, payload_periodo_iva, periodo_iva
):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(cuenta_contable="413501", activo=True)
    SaldoContableFactory(
        anio=periodo_iva.anio,
        mes=periodo_iva.mes,
        cuenta_contable=cuenta,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("500"),
        total_creditos=Decimal("0"),
    )
    casilla = BorradorImpuestoCasilla.objects.filter(
        tipo_impuesto=TipoImpuestoBorradorChoices.IVA,
        numero_casilla="28",
    ).first()
    BorradorImpuestoParametrizacion.objects.create(casilla=casilla, formula="413501")
    api_client.post(URL_CALCULAR, payload_periodo_iva, format="json")

    response = api_client.put(
        URL_VALORES,
        {
            **payload_periodo_iva,
            "valores": [{"casilla_id": casilla.id, "valor": "999.99"}],
        },
        format="json",
    )
    assert response.status_code == 200
    fila = next(
        c for c in response.data["data"]["casillas"] if c["numero_casilla"] == "28"
    )
    assert fila["valor_efectivo"] == 999.99
    assert fila["es_manual"] is True
    assert fila["origen"] == "manual"


@pytest.mark.django_db
def test_recalcular_tras_definitivo_legacy_permitido(
    api_client, admin, payload_periodo_iva
):
    api_client.force_authenticate(user=admin)
    casilla = BorradorImpuestoCasilla.objects.filter(
        tipo_impuesto=TipoImpuestoBorradorChoices.IVA,
        numero_casilla="29",
    ).first()
    BorradorImpuestoParametrizacion.objects.create(casilla=casilla, formula="5+5")

    api_client.post(URL_CALCULAR, payload_periodo_iva, format="json")
    declaracion = BorradorImpuestoDeclaracion.objects.get(
        tipo_impuesto=TipoImpuestoBorradorChoices.IVA,
        anio=payload_periodo_iva["anio"],
        mes=payload_periodo_iva["mes"],
    )
    declaracion.estado = EstadoBorradorImpuestoDeclaracionChoices.DEFINITIVO
    declaracion.save(update_fields=["estado", "updated_at"])

    response = api_client.post(URL_CALCULAR, payload_periodo_iva, format="json")
    assert response.status_code == 200
    assert response.data["data"]["es_editable"] is True
    assert (
        response.data["data"]["estado"]
        == EstadoBorradorImpuestoDeclaracionChoices.BORRADOR
    )

    response_valores = api_client.put(
        URL_VALORES,
        {
            **payload_periodo_iva,
            "valores": [{"casilla_id": casilla.id, "valor": "100"}],
        },
        format="json",
    )
    assert response_valores.status_code == 200


@pytest.mark.django_db
def test_preview_get_sin_calcular_404(api_client, admin, payload_periodo_iva):
    api_client.force_authenticate(user=admin)
    response = api_client.get(URL_PREVIEW, payload_periodo_iva)
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "BIMP_008"


@pytest.mark.django_db
def test_informe_json(api_client, admin, payload_periodo_iva):
    api_client.force_authenticate(user=admin)
    api_client.post(URL_CALCULAR, payload_periodo_iva, format="json")
    response = api_client.get(URL_INFORME, {**payload_periodo_iva, "formato": "json"})
    assert response.status_code == 200
    assert "casillas" in response.data["data"]


@pytest.mark.django_db
def test_periodo_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL_CALCULAR,
        {
            "tipo_impuesto": TipoImpuestoBorradorChoices.IVA,
            "anio": 2099,
            "mes": 1,
        },
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "BIMP_007"


@pytest.mark.django_db
def test_declaracion_persistida(api_client, admin, payload_periodo_iva):
    api_client.force_authenticate(user=admin)
    api_client.post(URL_CALCULAR, payload_periodo_iva, format="json")
    assert BorradorImpuestoDeclaracion.objects.filter(
        tipo_impuesto=TipoImpuestoBorradorChoices.IVA,
        anio=payload_periodo_iva["anio"],
        mes=payload_periodo_iva["mes"],
    ).exists()
