"""Pruebas informes comparativos contables."""

from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.plan_de_cuentas import (
    NaturalezaChoices,
    TipoCuentaChoices,
)
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    DocumentoCtItemFactory,
    PlanDeCuentasFactory,
    SaldoContableFactory,
)

URL_TER = "/api/contabilidad/informe/comparativo-tercero/"
URL_CP = "/api/contabilidad/informe/comparativo-cuenta-periodo/"
URL_GR = "/api/contabilidad/informe/comparativo-grupos-cuentas/"
URL_RG = "/api/contabilidad/informe/comparativo-cuentas-rango-periodos/"


@pytest.fixture
def periodo_2024(db):
    for mes in range(1, 13):
        PeriodoFactory(anio=2024, mes=mes, estado=EstadoPeriodoChoices.ABIERTO)


@pytest.fixture
def datos_comparativo(periodo_2024):
    mayor = PlanDeCuentasFactory(
        cuenta_contable="5",
        descripcion="Gastos",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        naturaleza=NaturalezaChoices.DEBITO,
        cuenta_padre=None,
    )
    detalle = PlanDeCuentasFactory(
        cuenta_contable="519505",
        descripcion="Gasto admin",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        naturaleza=NaturalezaChoices.DEBITO,
        cuenta_padre=mayor,
    )
    ingreso = PlanDeCuentasFactory(
        cuenta_contable="413505",
        descripcion="Ingreso",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        naturaleza=NaturalezaChoices.CREDITO,
        cuenta_padre=PlanDeCuentasFactory(
            cuenta_contable="4",
            descripcion="Ingresos",
            tipo_cuenta=TipoCuentaChoices.MAYOR,
            naturaleza=NaturalezaChoices.CREDITO,
            cuenta_padre=None,
        ),
    )
    tercero = TerceroFactory(descripcion="Cliente Alfa")
    doc = DocumentoCtFactory(anio=2024, mes=6, anulado=False)
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=detalle,
        tercero=tercero,
        valor_movimiento=Decimal("500"),
        debito_credito=DebitoCreditoChoices.DEBITO,
    )
    SaldoContableFactory(
        cuenta_contable=detalle,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("500"),
        total_creditos=Decimal("0"),
    )
    SaldoContableFactory(
        cuenta_contable=detalle,
        anio=2024,
        mes=7,
        saldo_anterior=Decimal("500"),
        total_debitos=Decimal("200"),
        total_creditos=Decimal("0"),
    )
    SaldoContableFactory(
        cuenta_contable=ingreso,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("300"),
    )
    return {
        "mayor": mayor,
        "detalle": detalle,
        "ingreso": ingreso,
        "tercero": tercero,
    }


@pytest.mark.django_db
def test_comparativo_tercero_json(api_client, admin, datos_comparativo):
    api_client.force_authenticate(user=admin)
    det = datos_comparativo["detalle"]
    resp = api_client.get(
        URL_TER,
        {
            "anio": 2024,
            "cuenta_contable": det.id,
            "formato": "json",
        },
    )
    assert resp.status_code == 200
    grupos = resp.json()["data"]["grupos"]
    assert len(grupos) == 1
    assert grupos[0]["filas"][0]["total"] == 500.0


@pytest.mark.django_db
def test_comparativo_cuenta_periodo_json(api_client, admin, datos_comparativo):
    api_client.force_authenticate(user=admin)
    det = datos_comparativo["detalle"]
    resp = api_client.get(
        URL_CP,
        {
            "periodo_1[anio]": 2024,
            "periodo_1[mes]": 6,
            "periodo_2[anio]": 2024,
            "periodo_2[mes]": 7,
            "cuenta_contable": det.id,
        },
    )
    assert resp.status_code == 200
    filas = resp.json()["data"]["filas_planas"]
    assert any(f["cuenta"] == "519505" for f in filas)


@pytest.mark.django_db
def test_comparativo_grupos_cuentas_json(api_client, admin, datos_comparativo):
    api_client.force_authenticate(user=admin)
    det = datos_comparativo["detalle"]
    ing = datos_comparativo["ingreso"]
    resp = api_client.get(
        URL_GR,
        {
            "periodo[anio]": 2024,
            "periodo[mes]": 6,
            "cuentas_1": det.id,
            "cuentas_2": ing.id,
        },
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    # Solo meses con movimiento (jun y jul en el fixture)
    assert len(data["filas"]) == 2
    assert {f["mes"] for f in data["filas"]} == {6, 7}
    assert "519505" in data["etiquetas_grupo"]["grupo_1"]
    assert "413505" in data["etiquetas_grupo"]["grupo_2"]
    # junio: débito 500 vs crédito 300
    fila_jun = next(f for f in data["filas"] if f["mes"] == 6)
    assert fila_jun["grupo_1"] == 500.0
    assert fila_jun["grupo_2"] == 300.0


@pytest.mark.django_db
def test_comparativo_grupos_expand_mayor_consolida_detalle(
    api_client, admin, datos_comparativo
):
    """Seleccionar la cuenta mayor debe ser equivalente a sumar su detalle."""
    api_client.force_authenticate(user=admin)
    mayor = datos_comparativo["mayor"]
    ing = datos_comparativo["ingreso"]
    resp = api_client.get(
        URL_GR,
        {
            "periodo[anio]": 2024,
            "periodo[mes]": 6,
            "cuentas_1": mayor.id,
            "cuentas_2": ing.id,
        },
    )
    assert resp.status_code == 200
    fila_jun = next(f for f in resp.json()["data"]["filas"] if f["mes"] == 6)
    assert fila_jun["grupo_1"] == 500.0


@pytest.mark.django_db
def test_comparativo_grupos_rechaza_cuenta_repetida(
    api_client, admin, datos_comparativo
):
    api_client.force_authenticate(user=admin)
    det = datos_comparativo["detalle"]
    resp = api_client.get(
        URL_GR,
        {
            "periodo[anio]": 2024,
            "periodo[mes]": 6,
            "cuentas_1": det.id,
            "cuentas_2": det.id,
        },
    )
    assert resp.status_code == 400
    assert resp.json()["errors"][0]["code"] == "INFCTCOMP_003"


@pytest.mark.django_db
def test_comparativo_cuenta_periodo_detalle_aparece_en_arbol(
    api_client, admin, datos_comparativo
):
    """Filtrar solo la cuenta detalle no debe dejar el árbol PDF vacío."""
    api_client.force_authenticate(user=admin)
    det = datos_comparativo["detalle"]
    resp = api_client.get(
        URL_CP,
        {
            "periodo_1[anio]": 2024,
            "periodo_1[mes]": 6,
            "periodo_2[anio]": 2024,
            "periodo_2[mes]": 7,
            "cuenta_contable": det.id,
        },
    )
    assert resp.status_code == 200
    arbol = resp.json()["data"]["filas_arbol"]
    assert len(arbol) >= 1
    assert arbol[0]["cuenta"] == "519505"
    assert arbol[0]["valores"][0] == 500.0


@pytest.mark.django_db
def test_comparativo_cuenta_periodo_padre_consolida_movimientos(
    api_client, admin, periodo_2024
):
    """
    El padre (1435) e intermedio (143505) deben mostrar la suma de detalle,
    aunque el intermedio esté tipado como detalle en el PUC.
    """
    mayor = PlanDeCuentasFactory(
        cuenta_contable="1435",
        descripcion="Mercancías",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        naturaleza=NaturalezaChoices.DEBITO,
        cuenta_padre=None,
    )
    intermedio = PlanDeCuentasFactory(
        cuenta_contable="143505",
        descripcion="Mercancías no fabricadas",
        tipo_cuenta=TipoCuentaChoices.DETALLE,  # tipificación defectuosa frecuente
        naturaleza=NaturalezaChoices.DEBITO,
        cuenta_padre=mayor,
    )
    d1 = PlanDeCuentasFactory(
        cuenta_contable="14350501",
        descripcion="No gravados",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        naturaleza=NaturalezaChoices.DEBITO,
        cuenta_padre=intermedio,
    )
    d2 = PlanDeCuentasFactory(
        cuenta_contable="14350503",
        descripcion="Bienes 19%",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        naturaleza=NaturalezaChoices.DEBITO,
        cuenta_padre=intermedio,
    )
    for cuenta, deb, cred in (
        (d1, "10000", "0"),
        (d2, "0", "146900"),
    ):
        SaldoContableFactory(
            cuenta_contable=cuenta,
            anio=2024,
            mes=6,
            saldo_anterior=Decimal("0"),
            total_debitos=Decimal(deb),
            total_creditos=Decimal(cred),
        )
        SaldoContableFactory(
            cuenta_contable=cuenta,
            anio=2024,
            mes=7,
            saldo_anterior=Decimal("0"),
            total_debitos=Decimal(deb),
            total_creditos=Decimal(cred),
        )

    api_client.force_authenticate(user=admin)
    resp = api_client.get(
        URL_CP,
        {
            "periodo_1[anio]": 2024,
            "periodo_1[mes]": 6,
            "periodo_2[anio]": 2024,
            "periodo_2[mes]": 7,
            "cuenta_contable": mayor.id,
        },
    )
    assert resp.status_code == 200
    arbol = resp.json()["data"]["filas_arbol"]
    assert arbol[0]["cuenta"] == "1435"
    # DC débitos − créditos: 10000 + (−146900) = −136900
    assert arbol[0]["valores"][0] == -136900.0
    assert arbol[0]["valores"][1] == -136900.0
    inter = arbol[0]["hijos"][0]
    assert inter["cuenta"] == "143505"
    assert inter["valores"][0] == -136900.0


@pytest.mark.django_db
def test_comparativo_grupos_cuentas_sin_todos_los_meses_del_anio(api_client, admin):
    """El informe anual no debe exigir períodos de enero a diciembre en catálogo."""
    PeriodoFactory(anio=2099, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    det = PlanDeCuentasFactory(
        cuenta_contable="519510",
        descripcion="Gasto prueba",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        naturaleza=NaturalezaChoices.DEBITO,
    )
    ing = PlanDeCuentasFactory(
        cuenta_contable="413510",
        descripcion="Ingreso prueba",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        naturaleza=NaturalezaChoices.CREDITO,
    )
    api_client.force_authenticate(user=admin)
    resp = api_client.get(
        URL_GR,
        {
            "periodo[anio]": 2099,
            "periodo[mes]": 6,
            "cuentas_1": det.id,
            "cuentas_2": ing.id,
        },
    )
    assert resp.status_code == 200
    assert len(resp.json()["data"]["filas"]) == 0


@pytest.mark.django_db
def test_comparativo_grupos_cuentas_periodo_seleccionado_inexistente(api_client, admin):
    det = PlanDeCuentasFactory(
        cuenta_contable="519511",
        descripcion="Gasto prueba",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        naturaleza=NaturalezaChoices.DEBITO,
    )
    ing = PlanDeCuentasFactory(
        cuenta_contable="413511",
        descripcion="Ingreso prueba",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        naturaleza=NaturalezaChoices.CREDITO,
    )
    api_client.force_authenticate(user=admin)
    resp = api_client.get(
        URL_GR,
        {
            "periodo[anio]": 2098,
            "periodo[mes]": 6,
            "cuentas_1": det.id,
            "cuentas_2": ing.id,
        },
    )
    assert resp.status_code == 404
    assert resp.json()["errors"][0]["code"] == "PER_003"


@pytest.mark.django_db
def test_comparativo_rango_periodos_json(api_client, admin, datos_comparativo):
    api_client.force_authenticate(user=admin)
    resp = api_client.get(
        URL_RG,
        {
            "anio": 2024,
            "mes_inicial": 6,
            "mes_final": 7,
            "modo": "CT",
            "presentacion": "D",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["bloques"]


@pytest.mark.django_db
def test_comparativo_cuenta_periodo_sin_cuenta(api_client, admin, datos_comparativo):
    api_client.force_authenticate(user=admin)
    resp = api_client.get(
        URL_CP,
        {
            "periodo_1[anio]": 2024,
            "periodo_1[mes]": 6,
            "periodo_2[anio]": 2024,
            "periodo_2[mes]": 7,
        },
    )
    assert resp.status_code == 400
    assert resp.json()["errors"][0]["code"] == "INFCTCOMP_002"


@pytest.mark.django_db
def test_comparativo_periodo_incompleto(api_client, admin, datos_comparativo):
    api_client.force_authenticate(user=admin)
    det = datos_comparativo["detalle"]
    resp = api_client.get(
        URL_CP,
        {
            "periodo_1[anio]": 2024,
            "periodo_2[anio]": 2024,
            "periodo_2[mes]": 7,
            "cuenta_contable": det.id,
        },
    )
    assert resp.status_code == 400
    assert resp.json()["errors"][0]["code"] == "INFCTCOMP_003"


@pytest.mark.django_db
def test_comparativo_tercero_valores_en_miles(api_client, admin, datos_comparativo):
    api_client.force_authenticate(user=admin)
    det = datos_comparativo["detalle"]
    resp = api_client.get(
        URL_TER,
        {
            "anio": 2024,
            "cuenta_contable": det.id,
            "valores_en_miles": "true",
        },
    )
    assert resp.status_code == 200
    total = resp.json()["data"]["grupos"][0]["filas"][0]["total"]
    assert total == 0.5


@pytest.mark.django_db
def test_comparativo_tercero_omite_cuentas_sin_movimiento(
    api_client, admin, datos_comparativo
):
    api_client.force_authenticate(user=admin)
    det = datos_comparativo["detalle"]
    sin_mov = PlanDeCuentasFactory(
        cuenta_contable="739595",
        descripcion="OTROS",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        naturaleza=NaturalezaChoices.DEBITO,
    )
    resp = api_client.get(
        URL_TER,
        {
            "anio": 2024,
            "cuenta_contable": [det.id, sin_mov.id],
            "formato": "json",
        },
    )
    assert resp.status_code == 200
    grupos = resp.json()["data"]["grupos"]
    assert len(grupos) == 1
    assert grupos[0]["cuenta"] == det.cuenta_contable


@pytest.mark.django_db
def test_comparativo_filtrar_arbol_con_movimiento():
    from ewoa.contabilidad.services.comparativo_contable_base import (
        ComparativoContableBase,
    )

    arbol = [
        {
            "cuenta": "1",
            "valores": [0, 0],
            "hijos": [
                {"cuenta": "11", "valores": [100, 0], "hijos": []},
                {"cuenta": "12", "valores": [0, 0], "hijos": []},
            ],
        },
        {"cuenta": "2", "valores": [0, 0], "hijos": []},
    ]
    filtrado = ComparativoContableBase.filtrar_arbol_con_movimiento(arbol)
    assert len(filtrado) == 1
    assert filtrado[0]["cuenta"] == "1"
    assert len(filtrado[0]["hijos"]) == 1
    assert filtrado[0]["hijos"][0]["cuenta"] == "11"


@pytest.mark.django_db
def test_comparativo_escalar_miles_helpers():
    from decimal import Decimal

    from ewoa.contabilidad.services.comparativo_contable_base import (
        ComparativoContableBase,
    )

    assert ComparativoContableBase.float_informe(Decimal("500"), True) == 0.5
    assert ComparativoContableBase.floats_informe(
        [Decimal("1000"), Decimal("2500")], True
    ) == [1.0, 2.5]
    assert ComparativoContableBase.formatear_valor(Decimal("1500"), True) == "1,50"


@pytest.mark.django_db
def test_comparativo_rango_valores_en_miles(api_client, admin, datos_comparativo):
    api_client.force_authenticate(user=admin)
    resp = api_client.get(
        URL_RG,
        {
            "anio": 2024,
            "mes_inicial": 6,
            "mes_final": 7,
            "modo": "CT",
            "presentacion": "D",
            "valores_en_miles": "true",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["valores_en_miles"] is True


@pytest.mark.django_db
def test_comparativo_sin_autenticacion(api_client, datos_comparativo):
    det = datos_comparativo["detalle"]
    resp = api_client.get(URL_TER, {"anio": 2024, "cuenta_contable": det.id})
    assert resp.status_code == 401


@pytest.mark.django_db
def test_comparativo_sin_permiso(api_client, datos_comparativo):
    from ewoa.users.tests.factories import UserFactory

    user = UserFactory()
    api_client.force_authenticate(user=user)
    resp = api_client.get(
        URL_TER, {"anio": 2024, "cuenta_contable": datos_comparativo["detalle"].id}
    )
    assert resp.status_code == 403
    assert resp.json()["errors"][0]["code"] == "INFCTCOMP_001"


@pytest.mark.django_db
def test_comparativos_pdf_y_excel(api_client, admin, datos_comparativo):
    api_client.force_authenticate(user=admin)
    det = datos_comparativo["detalle"]
    ing = datos_comparativo["ingreso"]
    casos = [
        (URL_TER, {"anio": 2024, "cuenta_contable": det.id}),
        (
            URL_CP,
            {
                "periodo_1[anio]": 2024,
                "periodo_1[mes]": 6,
                "periodo_2[anio]": 2024,
                "periodo_2[mes]": 7,
                "cuenta_contable": det.id,
            },
        ),
        (
            URL_GR,
            {
                "periodo[anio]": 2024,
                "periodo[mes]": 6,
                "cuentas_1": det.id,
                "cuentas_2": ing.id,
            },
        ),
        (
            URL_RG,
            {
                "anio": 2024,
                "mes_inicial": 6,
                "mes_final": 7,
                "modo": "CT",
                "presentacion": "T",
            },
        ),
    ]
    for url, params in casos:
        pdf = api_client.get(url, {**params, "formato": "pdf"})
        assert pdf.status_code == 200
        assert len(b"".join(pdf.streaming_content)) > 300
        xlsx = api_client.get(url, {**params, "formato": "excel"})
        assert xlsx.status_code == 200
        assert len(xlsx.content) > 300


@pytest.mark.skipif(
    os.environ.get("GUARDAR_INFORMES_MUESTRA") != "1",
    reason="Solo genera muestras con GUARDAR_INFORMES_MUESTRA=1",
)
@pytest.mark.django_db
def test_comparativos_export_muestra(api_client, admin, datos_comparativo):
    api_client.force_authenticate(user=admin)
    det = datos_comparativo["detalle"]
    ing = datos_comparativo["ingreso"]
    destino = Path("tmp/informes_muestra/comparativos")
    destino.mkdir(parents=True, exist_ok=True)

    casos = {
        "tercero": (URL_TER, {"anio": 2024, "cuenta_contable": det.id}),
        "cuenta_periodo": (
            URL_CP,
            {
                "periodo_1[anio]": 2024,
                "periodo_1[mes]": 6,
                "periodo_2[anio]": 2024,
                "periodo_2[mes]": 7,
                "cuenta_contable": det.id,
            },
        ),
        "grupos_cuentas": (
            URL_GR,
            {
                "periodo[anio]": 2024,
                "periodo[mes]": 6,
                "cuentas_1": det.id,
                "cuentas_2": ing.id,
            },
        ),
        "rango_periodos": (
            URL_RG,
            {
                "anio": 2024,
                "mes_inicial": 6,
                "mes_final": 7,
                "modo": "CT",
                "presentacion": "T",
            },
        ),
    }
    for slug, (url, params) in casos.items():
        pdf = api_client.get(url, {**params, "formato": "pdf"})
        (destino / f"comparativo_{slug}.pdf").write_bytes(
            b"".join(pdf.streaming_content)
        )
        xlsx = api_client.get(url, {**params, "formato": "excel"})
        (destino / f"comparativo_{slug}.xlsx").write_bytes(xlsx.content)

    assert (destino / "comparativo_tercero.pdf").stat().st_size > 0
