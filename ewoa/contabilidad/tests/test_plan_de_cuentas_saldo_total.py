from decimal import Decimal

import pytest

from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    DocumentoCtItemFactory,
    PlanDeCuentasFactory,
    SaldoContableFactory,
)

URL = "/api/contabilidad/plan-de-cuentas/"


@pytest.mark.django_db
def test_saldo_total_cuenta_detalle(api_client, admin):
    api_client.force_authenticate(user=admin)
    detalle = PlanDeCuentasFactory(
        cuenta_contable="11050501",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    SaldoContableFactory(
        cuenta_contable=detalle,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("100"),
        total_debitos=Decimal("50"),
        total_creditos=Decimal("20"),
    )
    SaldoContableFactory(
        cuenta_contable=detalle,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("200"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("30"),
    )

    response = api_client.get(f"{URL}{detalle.id}/saldo-total/")

    assert response.status_code == 200
    assert response.data["message"] == "Saldo total de cuenta"
    assert response.data["data"]["cuenta_id"] == detalle.id
    assert response.data["data"]["anio"] == 2024
    assert response.data["data"]["mes"] == 6
    assert Decimal(response.data["data"]["saldo_total"]) == Decimal("300")


@pytest.mark.django_db
def test_saldo_total_cuenta_mayor_suma_descendientes_detalle(api_client, admin):
    api_client.force_authenticate(user=admin)
    clase = PlanDeCuentasFactory(
        cuenta_contable="1",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    detalle_uno = PlanDeCuentasFactory(
        cuenta_contable="11050501",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=clase,
    )
    detalle_dos = PlanDeCuentasFactory(
        cuenta_contable="13050501",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=clase,
    )
    PlanDeCuentasFactory(
        cuenta_contable="2",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )
    SaldoContableFactory(
        cuenta_contable=detalle_uno,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("100"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("0"),
    )
    SaldoContableFactory(
        cuenta_contable=detalle_dos,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("250"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("0"),
    )

    response = api_client.get(f"{URL}{clase.id}/saldo-total/")

    assert response.status_code == 200
    assert Decimal(response.data["data"]["saldo_total"]) == Decimal("350")


@pytest.mark.django_db
def test_saldo_total_sin_movimientos_retorna_cero(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="1",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
    )

    response = api_client.get(f"{URL}{cuenta.id}/saldo-total/")

    assert response.status_code == 200
    assert response.data["data"]["anio"] is None
    assert response.data["data"]["mes"] is None
    assert Decimal(response.data["data"]["saldo_total"]) == Decimal("0")


@pytest.mark.django_db
def test_saldo_total_usa_periodo_de_la_cuenta_no_global(api_client, admin):
    """No debe tomar un mes global de otra cuenta donde esta no tiene filas."""
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="11200501",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    otra = PlanDeCuentasFactory(
        cuenta_contable="51352501",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    SaldoContableFactory(
        cuenta_contable=cuenta,
        anio=2026,
        mes=6,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("100000"),
        total_creditos=Decimal("0"),
    )
    # Período más reciente global, pero sin saldo de `cuenta`
    SaldoContableFactory(
        cuenta_contable=otra,
        anio=2026,
        mes=7,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("1"),
        total_creditos=Decimal("0"),
    )

    response = api_client.get(f"{URL}{cuenta.id}/saldo-total/")

    assert response.status_code == 200
    assert response.data["data"]["anio"] == 2026
    assert response.data["data"]["mes"] == 6
    assert Decimal(response.data["data"]["saldo_total"]) == Decimal("100000")


@pytest.mark.django_db
def test_saldo_total_ignora_mes_13_cierre_si_hay_mes_operativo(api_client, admin):
    """Mes 13 no debe tapar el saldo del último mes 1–12 (p. ej. julio)."""
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="11200502",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    SaldoContableFactory(
        cuenta_contable=cuenta,
        anio=2026,
        mes=7,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("365000"),
        total_creditos=Decimal("1612000"),
    )
    SaldoContableFactory(
        cuenta_contable=cuenta,
        anio=2026,
        mes=13,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("0"),
    )

    response = api_client.get(f"{URL}{cuenta.id}/saldo-total/")

    assert response.status_code == 200
    assert response.data["data"]["anio"] == 2026
    assert response.data["data"]["mes"] == 7
    assert Decimal(response.data["data"]["saldo_total"]) == Decimal("-1247000")


@pytest.mark.django_db
def test_saldo_total_fallback_desde_movimientos_si_no_hay_saldo_contable(
    api_client, admin
):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="24081501",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    doc = DocumentoCtFactory(anulado=False, fecha_texto="2026-07-24")
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=cuenta,
        debito_credito=DebitoCreditoChoices.DEBITO,
        valor_movimiento=Decimal("19000"),
        numero_item=1,
    )
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=cuenta,
        debito_credito=DebitoCreditoChoices.CREDITO,
        valor_movimiento=Decimal("1000"),
        numero_item=2,
    )

    response = api_client.get(f"{URL}{cuenta.id}/saldo-total/")

    assert response.status_code == 200
    assert response.data["data"]["anio"] is None
    assert response.data["data"]["mes"] is None
    assert Decimal(response.data["data"]["saldo_total"]) == Decimal("18000")


@pytest.mark.django_db
def test_saldo_total_fallback_si_saldo_contable_cero_con_movimientos(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="13553001",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    SaldoContableFactory(
        cuenta_contable=cuenta,
        anio=2026,
        mes=7,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("0"),
    )
    doc = DocumentoCtFactory(anulado=False, fecha_texto="2026-07-24")
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=cuenta,
        debito_credito=DebitoCreditoChoices.DEBITO,
        valor_movimiento=Decimal("46800"),
        numero_item=1,
    )

    response = api_client.get(f"{URL}{cuenta.id}/saldo-total/")

    assert response.status_code == 200
    assert Decimal(response.data["data"]["saldo_total"]) == Decimal("46800")


@pytest.mark.django_db
def test_saldo_total_desglose_desde_movimientos_si_saldo_contable_cero(
    api_client, admin
):
    from ewoa.common.tests.factories import CentroDeCostoFactory

    api_client.force_authenticate(user=admin)
    centro = CentroDeCostoFactory(descripcion="Operaciones")
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="51050502",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_centro_costo=True,
    )
    SaldoContableFactory(
        cuenta_contable=cuenta,
        anio=2026,
        mes=7,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("0"),
    )
    doc = DocumentoCtFactory(anulado=False, fecha_texto="2026-07-24")
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=cuenta,
        centro_costo=centro,
        debito_credito=DebitoCreditoChoices.DEBITO,
        valor_movimiento=Decimal("46800"),
        numero_item=1,
    )

    response = api_client.get(f"{URL}{cuenta.id}/saldo-total/")

    assert response.status_code == 200
    assert Decimal(response.data["data"]["saldo_total"]) == Decimal("46800")
    desglose = response.data["data"]["desglose_centros_costo"]
    assert len(desglose) == 1
    assert Decimal(desglose[0]["saldo"]) == Decimal("46800")


@pytest.mark.django_db
def test_saldo_total_sin_permiso_api(api_client):
    from ewoa.users.tests.factories import UserFactory

    user = UserFactory()
    api_client.force_authenticate(user=user)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)

    response = api_client.get(f"{URL}{cuenta.id}/saldo-total/")

    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "PUC_001"


@pytest.mark.django_db
def test_saldo_total_incluye_desglose_centros_costo(api_client, admin):
    from ewoa.common.tests.factories import CentroDeCostoFactory

    api_client.force_authenticate(user=admin)
    centro_a = CentroDeCostoFactory(descripcion="Administración")
    centro_b = CentroDeCostoFactory(descripcion="Ventas")
    detalle = PlanDeCuentasFactory(
        cuenta_contable="51050501",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_centro_costo=True,
    )
    SaldoContableFactory(
        cuenta_contable=detalle,
        anio=2024,
        mes=6,
        centro_costo=centro_a,
        saldo_anterior=Decimal("100"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("0"),
    )
    SaldoContableFactory(
        cuenta_contable=detalle,
        anio=2024,
        mes=6,
        centro_costo=centro_b,
        saldo_anterior=Decimal("50"),
        total_debitos=Decimal("20"),
        total_creditos=Decimal("10"),
    )

    response = api_client.get(f"{URL}{detalle.id}/saldo-total/")

    assert response.status_code == 200
    desglose = response.data["data"]["desglose_centros_costo"]
    assert len(desglose) == 2
    assert Decimal(desglose[0]["saldo"]) == Decimal("100")
    assert Decimal(desglose[1]["saldo"]) == Decimal("60")


@pytest.mark.django_db
def test_saldo_total_sin_desglose_si_no_requiere_centro_costo(api_client, admin):
    api_client.force_authenticate(user=admin)
    detalle = PlanDeCuentasFactory(
        cuenta_contable="11050502",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_centro_costo=False,
    )
    SaldoContableFactory(
        cuenta_contable=detalle,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("100"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("0"),
    )

    response = api_client.get(f"{URL}{detalle.id}/saldo-total/")

    assert response.status_code == 200
    assert "desglose_centros_costo" not in response.data["data"]
