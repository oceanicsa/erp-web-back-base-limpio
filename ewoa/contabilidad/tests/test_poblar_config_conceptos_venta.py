import pytest
from django.core.management import call_command

from ewoa.contabilidad.models.config_conceptos_venta import ConfigConceptosVentaEmpresa
from ewoa.contabilidad.services.poblar_config_conceptos_venta_loader import (
    conceptos_venta_ya_cargados,
    poblar_config_conceptos_venta,
)


@pytest.fixture
def puc_cargado(db):
    call_command("poblar_plan_de_cuentas")


@pytest.mark.django_db
def test_poblar_config_conceptos_venta_asigna_cuatro_cuentas(puc_cargado):
    resultado = poblar_config_conceptos_venta()

    assert resultado.asignadas == 4
    assert not resultado.advertencias
    assert conceptos_venta_ya_cargados()

    registro = ConfigConceptosVentaEmpresa.objects.get()
    assert registro.cuenta_propina.cuenta_contable == "281505"
    assert registro.cuenta_bolsa.cuenta_contable == "249501"
    assert registro.cuenta_domicilio.cuenta_contable == "414505"
    assert registro.cuenta_flete.cuenta_contable == "414505"


@pytest.mark.django_db
def test_poblar_config_conceptos_venta_idempotente(puc_cargado):
    poblar_config_conceptos_venta()
    resultado = poblar_config_conceptos_venta()

    assert resultado.asignadas == 0
    assert resultado.omitidas == 4
