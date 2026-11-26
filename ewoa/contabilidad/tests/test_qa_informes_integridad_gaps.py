"""QA informes — gaps de integridad (ER/BG/IS)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.models.documento_ct import EstadoEdicionDocumentoCtChoices
from ewoa.contabilidad.models.documento_ct_item import (
    DebitoCreditoChoices,
    DocumentoCtItem,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    DocumentoCtItemFactory,
    PlanDeCuentasFactory,
    SaldoContableFactory,
)
from ewoa.contabilidad.utils.movimiento_contable import filtro_q_movimientos_vigentes

URL_BALANCE = "/api/contabilidad/informe/balance-general/"
URL_ER = "/api/contabilidad/informe/estado-resultados/"


def _params_periodo(**extra):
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


@pytest.mark.django_db
def test_bg01_ecuacion_patrimonial_en_grafica(api_client, admin, periodo_2024_06):
    """BG-01: Activo = |Pasivo| + |Patrimonio| en la gráfica."""
    api_client.force_authenticate(user=admin)
    activo = PlanDeCuentasFactory(
        cuenta_contable="1", tipo_cuenta=TipoCuentaChoices.MAYOR, cuenta_padre=None
    )
    pasivo = PlanDeCuentasFactory(
        cuenta_contable="2", tipo_cuenta=TipoCuentaChoices.MAYOR, cuenta_padre=None
    )
    patrimonio = PlanDeCuentasFactory(
        cuenta_contable="3", tipo_cuenta=TipoCuentaChoices.MAYOR, cuenta_padre=None
    )
    det_a = PlanDeCuentasFactory(
        cuenta_contable="110505",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=activo,
    )
    det_p = PlanDeCuentasFactory(
        cuenta_contable="210505",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=pasivo,
    )
    det_pat = PlanDeCuentasFactory(
        cuenta_contable="310505",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=patrimonio,
    )
    SaldoContableFactory(
        cuenta_contable=det_a,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("1500"),
        total_creditos=Decimal("0"),
    )
    SaldoContableFactory(
        cuenta_contable=det_p,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("500"),
    )
    SaldoContableFactory(
        cuenta_contable=det_pat,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("1000"),
    )

    response = api_client.get(URL_BALANCE, _params_periodo())
    assert response.status_code == 200
    g = response.data["data"]["grafica"]
    activo_v = abs(Decimal(str(g["activo"])))
    pasivo_v = abs(Decimal(str(g["pasivo"])))
    patrimonio_v = abs(Decimal(str(g["patrimonio"])))
    assert activo_v == pasivo_v + patrimonio_v


@pytest.mark.django_db
def test_bg02_utilidad_er_no_entra_en_clases_balance(
    api_client, admin, periodo_2024_06
):
    """BG-02 (producto): utilidad vive en ER (clases 4-7); BG solo 1-3.

    La conciliación patrimonial post-cierre usa cuentas de clase 3;
    este test fija el contrato actual del informe.
    """
    api_client.force_authenticate(user=admin)
    ingresos = PlanDeCuentasFactory(
        cuenta_contable="4", tipo_cuenta=TipoCuentaChoices.MAYOR, cuenta_padre=None
    )
    det_ing = PlanDeCuentasFactory(
        cuenta_contable="413505",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=ingresos,
    )
    SaldoContableFactory(
        cuenta_contable=det_ing,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("200"),
    )

    er = api_client.get(URL_ER, _params_periodo())
    assert er.status_code == 200
    assert "utilidad" in er.data["data"]

    bg = api_client.get(URL_BALANCE, _params_periodo())
    assert bg.status_code == 200
    cuentas_bg = {f["cuenta"] for f in bg.data["data"]["filas"]}
    assert "4" not in cuentas_bg


@pytest.mark.django_db
def test_er06_movimientos_en_edicion_siguen_vigentes(
    api_client, admin, periodo_2024_06
):
    """ER-06 producto: filtro vigente NO excluye EN_EDICION (solo anulados).

    La matriz QA pedía excluir borradores; en Oceanic los ítems impactan
    saldos/movimientos desde que existen en ctm_documento_item.
    """
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="110505",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=PlanDeCuentasFactory(
            cuenta_contable="1", tipo_cuenta=TipoCuentaChoices.MAYOR, cuenta_padre=None
        ),
    )
    doc = DocumentoCtFactory(
        usuario=admin,
        anio=2024,
        mes=6,
        dia=10,
        estado_edicion=EstadoEdicionDocumentoCtChoices.EN_EDICION,
        anulado=False,
    )
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=cuenta,
        debito_credito=DebitoCreditoChoices.DEBITO,
        valor_movimiento=Decimal("75.00"),
    )

    vigentes = DocumentoCtItem.objects.filter(filtro_q_movimientos_vigentes())
    assert vigentes.filter(documento_id=doc.id).exists()

    doc.anulado = True
    doc.save(update_fields=["anulado"])
    vigentes2 = DocumentoCtItem.objects.filter(filtro_q_movimientos_vigentes())
    assert not vigentes2.filter(documento_id=doc.id).exists()


@pytest.mark.django_db
def test_bg06_balance_periodo_cerrado_genera_ok(api_client, admin):
    """BG-06: informe se genera con período cerrado."""
    api_client.force_authenticate(user=admin)
    PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.CERRADO)
    activo = PlanDeCuentasFactory(
        cuenta_contable="1", tipo_cuenta=TipoCuentaChoices.MAYOR, cuenta_padre=None
    )
    det = PlanDeCuentasFactory(
        cuenta_contable="110505",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=activo,
    )
    SaldoContableFactory(
        cuenta_contable=det,
        anio=2024,
        mes=6,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("10"),
        total_creditos=Decimal("0"),
    )
    response = api_client.get(URL_BALANCE, _params_periodo())
    assert response.status_code == 200
    assert response.data["data"]["grafica"]["activo"] == 10.0
