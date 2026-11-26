"""Pruebas informe Balance General y configuración de firmas."""

from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.management import call_command

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory, SaldoContableFactory
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.users.tests.factories import UserFactory

URL_BALANCE = "/api/contabilidad/informe/balance-general/"
URL_FIRMAS = "/api/contabilidad/configuracion/firmas/"


def _params_base(**extra):
    base = {
        "periodo_inicial[anio]": 2024,
        "periodo_inicial[mes]": 6,
        "periodo_final[anio]": 2024,
        "periodo_final[mes]": 6,
        "presentacion": "T",
    }
    base.update(extra)
    return base


@pytest.fixture
def periodo_2024_06(db):
    return PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)


@pytest.fixture
def arbol_balance(periodo_2024_06):
    activo = PlanDeCuentasFactory(
        cuenta_contable="1",
        descripcion="Activo",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    pasivo = PlanDeCuentasFactory(
        cuenta_contable="2",
        descripcion="Pasivo",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    patrimonio = PlanDeCuentasFactory(
        cuenta_contable="3",
        descripcion="Patrimonio",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    gastos = PlanDeCuentasFactory(
        cuenta_contable="5",
        descripcion="Gastos",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    detalle_a = PlanDeCuentasFactory(
        cuenta_contable="110505",
        descripcion="Caja",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=activo,
    )
    detalle_b = PlanDeCuentasFactory(
        cuenta_contable="210505",
        descripcion="Proveedores",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=pasivo,
    )
    detalle_c = PlanDeCuentasFactory(
        cuenta_contable="310505",
        descripcion="Capital",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=patrimonio,
    )
    detalle_gasto = PlanDeCuentasFactory(
        cuenta_contable="510505",
        descripcion="Gasto operativo",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=gastos,
    )
    SaldoContableFactory(
        cuenta_contable=detalle_a,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("1000"),
        total_creditos=Decimal("0"),
    )
    SaldoContableFactory(
        cuenta_contable=detalle_b,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("400"),
    )
    SaldoContableFactory(
        cuenta_contable=detalle_c,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("600"),
    )
    SaldoContableFactory(
        cuenta_contable=detalle_gasto,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("999"),
        total_creditos=Decimal("0"),
    )
    return {
        "activo": activo,
        "pasivo": pasivo,
        "patrimonio": patrimonio,
        "gastos": gastos,
    }


@pytest.mark.django_db
def test_balance_general_json_basico(api_client, admin, arbol_balance):
    api_client.force_authenticate(user=admin)
    response = api_client.get(URL_BALANCE, _params_base())

    assert response.status_code == 200
    data = response.data["data"]
    assert "grafica" in data
    assert data["grafica"]["activo"] == 1000.0
    assert data["grafica"]["pasivo"] == -400.0
    assert data["grafica"]["patrimonio"] == -600.0

    cuentas = {f["cuenta"] for f in data["filas"]}
    assert "1" in cuentas
    assert "2" in cuentas
    assert "3" in cuentas
    assert "5" not in cuentas

    raiz_activo = next(f for f in data["filas"] if f["cuenta"] == "1")
    assert "saldo_anterior" not in raiz_activo
    assert raiz_activo["saldo_final"] == 1000.0


@pytest.mark.django_db
def test_balance_general_rollup_cuenta_detalle_con_hijo(periodo_2024_06):
    """PUC con nivel intermedio DETALLE y hoja DETALLE (caso Navixport 130505)."""
    activo = PlanDeCuentasFactory(
        cuenta_contable="1",
        descripcion="Activo",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    padre_m = PlanDeCuentasFactory(
        cuenta_contable="1305",
        descripcion="Clientes",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=activo,
    )
    padre_d = PlanDeCuentasFactory(
        cuenta_contable="130505",
        descripcion="Nacionales",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=padre_m,
    )
    hoja = PlanDeCuentasFactory(
        cuenta_contable="13050501",
        descripcion="Clientes Nacionales",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=padre_d,
    )
    SaldoContableFactory(
        cuenta_contable=hoja,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("39971200.12"),
        total_creditos=Decimal("0"),
    )
    from ewoa.contabilidad.services.balance_general_service import (
        BalanceGeneralService,
    )
    from ewoa.contabilidad.services.informe_contable_saldos_service import (
        InformeContableSaldosService,
    )

    params = BalanceGeneralService.params_desde_query(
        {
            "periodo_inicial[anio]": 2024,
            "periodo_inicial[mes]": 6,
            "periodo_final[anio]": 2024,
            "periodo_final[mes]": 6,
            "presentacion": "T",
        }
    )
    _filas, grafica = InformeContableSaldosService.calcular_filas(params)
    assert grafica["activo"] == Decimal("39971200.12")


@pytest.mark.django_db
def test_balance_general_saldos_terceros(api_client, admin, periodo_2024_06):
    api_client.force_authenticate(user=admin)
    activo = PlanDeCuentasFactory(
        cuenta_contable="1",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    detalle = PlanDeCuentasFactory(
        cuenta_contable="110505",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=activo,
    )
    tercero_a = TerceroFactory(descripcion="Tercero A")
    tercero_b = TerceroFactory(descripcion="Tercero B")
    SaldoContableFactory(
        cuenta_contable=detalle,
        tercero=tercero_a,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("600"),
        total_creditos=Decimal("0"),
    )
    SaldoContableFactory(
        cuenta_contable=detalle,
        tercero=tercero_b,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("400"),
        total_creditos=Decimal("0"),
    )

    response = api_client.get(URL_BALANCE, _params_base(saldos_terceros="true"))
    assert response.status_code == 200
    data = response.data["data"]
    assert data["grafica"]["activo"] == 1000.0

    raiz = next(f for f in data["filas"] if f["cuenta"] == "1")
    assert raiz["saldo_final"] == 1000.0
    detalle_fila = next(h for h in raiz["hijos"] if h["cuenta"] == "110505")
    assert detalle_fila["saldo_final"] == 1000.0
    terceros = [h for h in detalle_fila["hijos"] if h["es_tercero"]]
    assert len(terceros) == 2
    assert sorted(h["saldo_final"] for h in terceros) == [400.0, 600.0]


@pytest.mark.django_db
def test_balance_general_rango_multi_mes(api_client, admin, periodo_2024_06):
    api_client.force_authenticate(user=admin)
    PeriodoFactory(anio=2024, mes=7, estado=EstadoPeriodoChoices.ABIERTO)
    activo = PlanDeCuentasFactory(
        cuenta_contable="1",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    detalle = PlanDeCuentasFactory(
        cuenta_contable="110505",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=activo,
    )
    SaldoContableFactory(
        cuenta_contable=detalle,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("750"),
        total_creditos=Decimal("0"),
    )

    response = api_client.get(
        URL_BALANCE,
        _params_base(
            **{
                "periodo_final[anio]": 2024,
                "periodo_final[mes]": 7,
            }
        ),
    )
    assert response.status_code == 200
    assert response.data["data"]["grafica"]["activo"] == 750.0


@pytest.mark.django_db
def test_balance_general_periodo_invalido_pdf(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(
        URL_BALANCE,
        _params_base(
            formato="pdf",
            **{
                "periodo_inicial[anio]": 2099,
                "periodo_inicial[mes]": 1,
                "periodo_final[anio]": 2099,
                "periodo_final[mes]": 1,
            },
        ),
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "INFCTBG_002"


@pytest.mark.django_db
def test_balance_general_sin_autenticacion(api_client, arbol_balance):
    response = api_client.get(URL_BALANCE, _params_base())
    assert response.status_code == 401


@pytest.mark.django_db
def test_balance_general_oculta_saldos_cero(api_client, admin, periodo_2024_06):
    api_client.force_authenticate(user=admin)
    activo = PlanDeCuentasFactory(
        cuenta_contable="1",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    detalle = PlanDeCuentasFactory(
        cuenta_contable="110505",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=activo,
    )
    SaldoContableFactory(
        cuenta_contable=detalle,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("0"),
    )

    response = api_client.get(URL_BALANCE, _params_base(mostrar_saldos_cero="false"))
    assert response.status_code == 200
    assert response.data["data"]["filas"] == []


@pytest.mark.django_db
def test_balance_general_mayor_con_hijas_opuestas_se_muestra(
    api_client, admin, periodo_2024_06
):
    api_client.force_authenticate(user=admin)
    activo = PlanDeCuentasFactory(
        cuenta_contable="1",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    grupo = PlanDeCuentasFactory(
        cuenta_contable="11",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=activo,
    )
    detalle_a = PlanDeCuentasFactory(
        cuenta_contable="110505",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=grupo,
    )
    detalle_b = PlanDeCuentasFactory(
        cuenta_contable="110506",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=grupo,
    )
    SaldoContableFactory(
        cuenta_contable=detalle_a,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("100"),
        total_creditos=Decimal("0"),
    )
    SaldoContableFactory(
        cuenta_contable=detalle_b,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("100"),
    )

    response = api_client.get(URL_BALANCE, _params_base(mostrar_saldos_cero="false"))
    raiz = next(f for f in response.data["data"]["filas"] if f["cuenta"] == "1")
    cuentas_hijas = {h["cuenta"] for h in raiz["hijos"]}
    assert "11" in cuentas_hijas


@pytest.mark.django_db
def test_balance_general_sin_permiso(api_client, arbol_balance):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    response = api_client.get(URL_BALANCE, _params_base())
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] in ("INFCTFINAN_001", "PERMISSION_DENIED")


@pytest.mark.django_db
def test_configuracion_firmas_get_post(api_client, admin):
    api_client.force_authenticate(user=admin)
    get_resp = api_client.get(URL_FIRMAS)
    assert get_resp.status_code == 200
    assert "representante_legal" in get_resp.data["data"]["firmas"]

    post_resp = api_client.post(
        URL_FIRMAS,
        {
            "firmas": {
                "representante_legal": {
                    "nombre": "Ana Pérez",
                    "identificacion": "123456",
                },
                "contador": {
                    "nombre": "Luis Gómez",
                    "identificacion": "987654",
                    "tarjeta_profesional": "TP-123",
                },
            }
        },
        format="json",
    )
    assert post_resp.status_code == 200
    assert (
        post_resp.data["data"]["firmas"]["representante_legal"]["nombre"] == "Ana Pérez"
    )
    assert ConfiguracionGeneral.objects.filter(
        configuracion="contador_tarjeta_profesional",
        valor_texto="TP-123",
    ).exists()


@pytest.mark.django_db
def test_balance_general_pdf_y_excel(api_client, admin, arbol_balance):
    api_client.force_authenticate(user=admin)
    pdf = api_client.get(URL_BALANCE, _params_base(formato="pdf"))
    assert pdf.status_code == 200
    assert pdf["Content-Type"] == "application/pdf"
    pdf_bytes = b"".join(pdf.streaming_content)
    assert pdf_bytes[:4] == b"%PDF"

    xlsx = api_client.get(URL_BALANCE, _params_base(formato="excel"))
    assert xlsx.status_code == 200
    assert "spreadsheetml" in xlsx["Content-Type"]
    assert xlsx.content[:2] == b"PK"


@pytest.mark.django_db
@pytest.mark.informe_muestra
def test_balance_general_export_muestra(api_client, admin, arbol_balance, tmp_path):
    if os.environ.get("GUARDAR_INFORMES_MUESTRA") != "1":
        pytest.skip("Defina GUARDAR_INFORMES_MUESTRA=1 para generar muestras locales")

    from ewoa.core.models.configuracion_general import ConfiguracionGeneral

    ConfiguracionGeneral.objects.update_or_create(
        configuracion="representante_legal_nombre",
        defaults={"valor_texto": "María Fernanda López"},
    )
    ConfiguracionGeneral.objects.update_or_create(
        configuracion="contador_nombre",
        defaults={"valor_texto": "Carlos Andrés Ruiz"},
    )
    ConfiguracionGeneral.objects.update_or_create(
        configuracion="contador_tarjeta_profesional",
        defaults={"valor_texto": "TP-123456"},
    )

    api_client.force_authenticate(user=admin)
    destino = Path("tmp/informes_muestra/balance_general")
    destino.mkdir(parents=True, exist_ok=True)

    for presentacion in ("T", "D"):
        pdf = api_client.get(
            URL_BALANCE,
            _params_base(
                formato="pdf", presentacion=presentacion, incluir_firmas="true"
            ),
        )
        (destino / f"balance_general_{presentacion}.pdf").write_bytes(
            b"".join(pdf.streaming_content)
        )

        xlsx = api_client.get(
            URL_BALANCE,
            _params_base(
                formato="excel", presentacion=presentacion, incluir_firmas="true"
            ),
        )
        (destino / f"balance_general_{presentacion}.xlsx").write_bytes(xlsx.content)

    assert (destino / "balance_general_T.pdf").stat().st_size > 0


@pytest.mark.django_db
def test_balance_general_con_puc_real(api_client, admin):
    call_command("poblar_plan_de_cuentas", verbosity=0)
    PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)

    api_client.force_authenticate(user=admin)
    response = api_client.get(
        URL_BALANCE,
        _params_base(
            **{
                "periodo_inicial[anio]": 2024,
                "periodo_inicial[mes]": 1,
                "periodo_final[anio]": 2024,
                "periodo_final[mes]": 1,
                "presentacion": "N2",
            }
        ),
    )
    assert response.status_code == 200
    assert isinstance(response.data["data"]["filas"], list)
