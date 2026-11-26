from decimal import Decimal

import pytest
from django.core.management import call_command

from ewoa.contabilidad.models.gasto_cuenta_contable import (
    GastoCuentaContable,
    GastoImpuestoConsumoCuentaContable,
)
from ewoa.contabilidad.models.gasto_retencion_cuenta_contable import (
    GastoRetencionCuentaContable,
)
from ewoa.contabilidad.services.poblar_gasto_cuenta_contable_loader import (
    poblar_gasto_cuenta_contable,
)
from ewoa.inventory.data.gastos_catalogo_defaults import GASTOS_CATALOGO
from ewoa.inventory.services.poblar_gastos_catalogo_loader import poblar_gastos_catalogo


@pytest.fixture
def puc_y_gastos(db):
    call_command("poblar_plan_de_cuentas")
    poblar_gastos_catalogo()


@pytest.mark.django_db
def test_poblar_gasto_cuenta_contable_crea_base_iva_e_inc(puc_y_gastos):
    resultado = poblar_gasto_cuenta_contable()

    assert resultado.creadas == 17
    assert resultado.impuesto_consumo is True
    assert not any("no encontrada" in a.lower() for a in resultado.advertencias)

    inc = GastoImpuestoConsumoCuentaContable.objects.get()
    assert inc.cuenta_contable.cuenta_contable == "511595"

    arrendamiento = GastoCuentaContable.objects.select_related(
        "gasto", "cuenta_contable_gasto", "cuenta_contable_iva"
    ).get(gasto__codigo="G000102")
    assert arrendamiento.cuenta_contable_gasto.cuenta_contable == "512010"
    assert arrendamiento.cuenta_contable_iva.cuenta_contable == "240810"

    acueducto = GastoCuentaContable.objects.select_related(
        "cuenta_contable_gasto", "cuenta_contable_iva"
    ).get(gasto__codigo="G000101")
    assert acueducto.cuenta_contable_gasto.cuenta_contable == "513525"
    assert acueducto.cuenta_contable_iva_id is None

    combustible = GastoCuentaContable.objects.select_related("cuenta_contable_iva").get(
        gasto__codigo="G000105"
    )
    assert combustible.cuenta_contable_iva_id is None

    # Pruebas (G000117) no está en el diagrama.
    assert not GastoCuentaContable.objects.filter(gasto__codigo="G000117").exists()


@pytest.mark.django_db
def test_poblar_gasto_cuenta_contable_idempotente(puc_y_gastos):
    poblar_gasto_cuenta_contable()
    count = GastoCuentaContable.objects.count()

    resultado = poblar_gasto_cuenta_contable()

    assert resultado.creadas == 0
    assert resultado.omitidas == 17
    assert GastoCuentaContable.objects.count() == count


@pytest.mark.django_db
def test_asignar_conceptos_usa_cuentas_por_gasto(puc_y_gastos):
    from ewoa.contabilidad.models.concepto_retencion import ConceptoRetencion

    ConceptoRetencion.objects.create(
        concepto="Arrendamientos de bienes muebles.",
        anio=2026,
        pct_declarante=Decimal("2.5000"),
        pct_no_declarante=Decimal("3.5000"),
    )
    poblar_gasto_cuenta_contable()
    resultado = poblar_gastos_catalogo(asignar_conceptos=True)

    assert resultado.conceptos_asignados >= 1
    regla = GastoRetencionCuentaContable.objects.select_related(
        "cuenta_retefuente_declarante",
        "cuenta_retefuente_no_declarante",
        "cuenta_reteica_declarante",
    ).get(gasto__codigo="G000102")
    assert regla.cuenta_retefuente_declarante.cuenta_contable == "23653001"
    assert regla.cuenta_retefuente_no_declarante.cuenta_contable == "23653002"
    assert regla.cuenta_reteica_declarante.cuenta_contable == "236801"
    assert regla.cuenta_reteica_no_declarante.cuenta_contable == "236801"


@pytest.mark.django_db
def test_comando_poblar_gasto_cuenta_contable(puc_y_gastos):
    call_command("poblar_gasto_cuenta_contable")
    assert GastoCuentaContable.objects.count() == 17
    assert GastoImpuestoConsumoCuentaContable.objects.exists()


@pytest.mark.django_db
def test_catalogo_gastos_alineado_con_plantillas(puc_y_gastos):
    from ewoa.contabilidad.constants.gasto_cuenta_contable_defaults import (
        GASTOS_CUENTA_POR_CODIGO,
    )

    codigos_catalogo = {g.codigo for g in GASTOS_CATALOGO}
    assert set(GASTOS_CUENTA_POR_CODIGO) <= codigos_catalogo
