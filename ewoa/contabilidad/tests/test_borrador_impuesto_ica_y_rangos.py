"""
Tests — fórmulas básicas e ICA con actividades dinámicas (HU-BI-001).
"""

from decimal import Decimal

import pytest

from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.models.borrador_impuesto import (
    BorradorImpuestoCasilla,
    BorradorImpuestoParametrizacion,
)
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
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory, SaldoContableFactory

URL_CALCULAR = "/api/contabilidad/borrador-impuestos/preview/calcular/"
URL_VALORES = "/api/contabilidad/borrador-impuestos/preview/valores/"
URL_PARAM = "/api/contabilidad/borrador-impuestos/parametrizacion/"
URL_ICA_ACTIVIDADES = "/api/contabilidad/borrador-impuestos/ica/actividades/"


@pytest.fixture
def periodo_ica():
    return PeriodoFactory(anio=2024, mes=6)


@pytest.fixture
def payload_periodo_ica(periodo_ica):
    return {
        "tipo_impuesto": TipoImpuestoBorradorChoices.ICA,
        "anio": periodo_ica.anio,
        "mes": periodo_ica.mes,
    }


@pytest.mark.django_db
def test_formula_rechaza_rangos_puc():
    from ewoa.contabilidad.errors.errores_borrador_impuesto import (
        BorradorImpuestoFormulaInvalidaError,
    )

    with pytest.raises(BorradorImpuestoFormulaInvalidaError) as exc:
        validar_formula_parametrizacion("413501..413503")
    assert "rangos" in str(exc.value).lower()


@pytest.mark.django_db
def test_ica_calcular_crea_actividad_inicial(api_client, admin, payload_periodo_ica):
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL_CALCULAR, payload_periodo_ica, format="json")
    assert response.status_code == 200
    data = response.data["data"]
    assert data["tipo_impuesto"] == TipoImpuestoBorradorChoices.ICA
    assert len(data["actividades"]) == 1
    assert data["casillas"] == []
    act = data["actividades"][0]
    assert act["municipio"] == "Por definir"
    numeros = {c["numero_casilla"] for c in act["casillas"]}
    assert numeros == {"B1", "B2", "B3", "B4", "B5", "C1", "C2", "C3"}


@pytest.mark.django_db
def test_ica_b5_y_c3_por_actividad(api_client, admin, payload_periodo_ica):
    api_client.force_authenticate(user=admin)
    api_client.post(URL_CALCULAR, payload_periodo_ica, format="json")
    preview = api_client.get(
        "/api/contabilidad/borrador-impuestos/preview/",
        payload_periodo_ica,
    ).data["data"]
    actividad_id = preview["actividades"][0]["id"]
    casillas = {c["numero_casilla"]: c for c in preview["actividades"][0]["casillas"]}

    response = api_client.put(
        URL_VALORES,
        {
            **payload_periodo_ica,
            "valores": [
                {
                    "casilla_id": casillas["B1"]["casilla_id"],
                    "ica_actividad_id": actividad_id,
                    "valor": "1000",
                },
                {
                    "casilla_id": casillas["B2"]["casilla_id"],
                    "ica_actividad_id": actividad_id,
                    "valor": "100",
                },
                {
                    "casilla_id": casillas["B3"]["casilla_id"],
                    "ica_actividad_id": actividad_id,
                    "valor": "50",
                },
                {
                    "casilla_id": casillas["B4"]["casilla_id"],
                    "ica_actividad_id": actividad_id,
                    "valor": "50",
                },
                {
                    "casilla_id": casillas["C1"]["casilla_id"],
                    "ica_actividad_id": actividad_id,
                    "valor": "0.5",
                },
            ],
        },
        format="json",
    )
    assert response.status_code == 200
    act = response.data["data"]["actividades"][0]
    valores = {c["numero_casilla"]: c["valor_efectivo"] for c in act["casillas"]}
    assert valores["B5"] == 800.0
    assert valores["C3"] == 400.0


@pytest.mark.django_db
def test_ica_crear_segunda_actividad(api_client, admin, payload_periodo_ica):
    api_client.force_authenticate(user=admin)
    api_client.post(URL_CALCULAR, payload_periodo_ica, format="json")

    response = api_client.post(
        URL_ICA_ACTIVIDADES,
        {
            **payload_periodo_ica,
            "municipio": "Medellín",
            "codigo_actividad": "4711",
            "descripcion": "Comercio",
        },
        format="json",
    )
    assert response.status_code == 201
    assert len(response.data["data"]["actividades"]) == 2
    municipios = {a["municipio"] for a in response.data["data"]["actividades"]}
    assert municipios == {"Por definir", "Medellín"}


@pytest.mark.django_db
def test_ica_no_eliminar_ultima_actividad(api_client, admin, payload_periodo_ica):
    api_client.force_authenticate(user=admin)
    calc = api_client.post(URL_CALCULAR, payload_periodo_ica, format="json")
    actividad_id = calc.data["data"]["actividades"][0]["id"]

    response = api_client.delete(f"{URL_ICA_ACTIVIDADES}{actividad_id}/")
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "BIMP_003"


@pytest.mark.django_db
def test_saldo_naturaleza_credito_y_negativo_a_cero(periodo_ica):
    from ewoa.contabilidad.models.plan_de_cuentas import NaturalezaChoices
    from ewoa.contabilidad.services.borrador_impuesto_saldo_cuenta_service import (
        BorradorImpuestoSaldoCuentaService,
    )

    cuenta_credito = PlanDeCuentasFactory(
        cuenta_contable="413599",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        naturaleza=NaturalezaChoices.CREDITO,
        activo=True,
    )
    SaldoContableFactory(
        anio=periodo_ica.anio,
        mes=periodo_ica.mes,
        cuenta_contable=cuenta_credito,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("100"),
        total_creditos=Decimal("500"),
    )
    assert BorradorImpuestoSaldoCuentaService.saldo_final_cuenta(
        codigo_cuenta="413599",
        anio=periodo_ica.anio,
        mes=periodo_ica.mes,
    ) == Decimal("400.00")

    cuenta_debito = PlanDeCuentasFactory(
        cuenta_contable="510599",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        naturaleza=NaturalezaChoices.DEBITO,
        activo=True,
    )
    SaldoContableFactory(
        anio=periodo_ica.anio,
        mes=periodo_ica.mes,
        cuenta_contable=cuenta_debito,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("50"),
        total_creditos=Decimal("200"),
    )
    assert BorradorImpuestoSaldoCuentaService.saldo_final_cuenta(
        codigo_cuenta="510599",
        anio=periodo_ica.anio,
        mes=periodo_ica.mes,
    ) == Decimal("0.00")


@pytest.mark.django_db
def test_saldo_naturaleza_forzada_por_referencia(periodo_ica):
    from ewoa.contabilidad.models.plan_de_cuentas import NaturalezaChoices
    from ewoa.contabilidad.services.borrador_impuesto_formula_evaluator import (
        evaluar_formula_parametrizacion,
    )
    from ewoa.contabilidad.services.borrador_impuesto_saldo_cuenta_service import (
        BorradorImpuestoSaldoCuentaService,
    )

    cuenta_credito = PlanDeCuentasFactory(
        cuenta_contable="413588",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        naturaleza=NaturalezaChoices.CREDITO,
        activo=True,
    )
    SaldoContableFactory(
        anio=periodo_ica.anio,
        mes=periodo_ica.mes,
        cuenta_contable=cuenta_credito,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("100"),
        total_creditos=Decimal("500"),
    )

    saldos = BorradorImpuestoSaldoCuentaService.cargar_saldos_formulas(
        formulas=["@413588:C", "@413588:D"],
        anio=periodo_ica.anio,
        mes=periodo_ica.mes,
    )

    assert saldos["413588:C"] == Decimal("400.00")
    assert saldos["413588:D"] == Decimal("0.00")
    assert evaluar_formula_parametrizacion("@413588:C", saldos) == Decimal("400.00")
    assert evaluar_formula_parametrizacion("@413588:D", saldos) == Decimal("0.00")


@pytest.mark.django_db
def test_validar_formula_normaliza_sufijo_naturaleza():
    from ewoa.contabilidad.services.borrador_impuesto_formula_validator import (
        validar_formula_parametrizacion,
    )

    PlanDeCuentasFactory(
        cuenta_contable="240810",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )

    assert validar_formula_parametrizacion("@240810:c") == "@240810:C"


@pytest.mark.django_db
def test_evaluar_formula_division_por_cero_devuelve_cero():
    assert evaluar_formula_parametrizacion("10/0", {}) == Decimal("0.00")
    assert evaluar_formula_parametrizacion("5/(2-2)", {}) == Decimal("0.00")


@pytest.mark.django_db
def test_ica_crear_actividad_periodo_invalido(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL_ICA_ACTIVIDADES,
        {
            "tipo_impuesto": TipoImpuestoBorradorChoices.ICA,
            "anio": 2099,
            "mes": 1,
            "municipio": "Bogotá",
        },
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "BIMP_007"
