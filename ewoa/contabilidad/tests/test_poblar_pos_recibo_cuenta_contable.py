"""Pruebas — poblar cuentas contrapartida recibos POS."""

import pytest
from django.core.management import call_command

from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.pos_recibo_cuenta_contable import (
    PosReciboCuentaContable,
    TipoReciboPosCuentaContableChoices,
)
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory


@pytest.mark.django_db
def test_poblar_pos_recibo_cuenta_contable_crea_dos_registros():
    PlanDeCuentasFactory(
        cuenta_contable="429533",
        activo=True,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    PlanDeCuentasFactory(
        cuenta_contable="519595",
        activo=True,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )

    call_command("poblar_pos_recibo_cuenta_contable", verbosity=0)

    assert PosReciboCuentaContable.objects.count() == 2
    ingreso = PosReciboCuentaContable.objects.get(
        tipo_recibo=TipoReciboPosCuentaContableChoices.INGRESO
    )
    assert ingreso.cuenta_contable.cuenta_contable == "429533"
