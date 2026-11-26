"""
Tests — modelo NominaReglaContable.
"""

from __future__ import annotations

import pytest

from ewoa.common.tests.factories import CentroDeCostoFactory
from ewoa.contabilidad.constants.nomina_contabilidad import (
    BLOQUE_NOM,
    CODIGO_CONTRAPARTIDA_DIFERENCIA,
    TERCERO_EMPLEADO,
    TIPO_REGLA_CONTRAPARTIDA,
    TIPO_REGLA_DEVENGO,
)
from ewoa.contabilidad.models.nomina_regla_contable import NominaReglaContable
from ewoa.contabilidad.tests.nomina_contabilidad_helpers import (
    concepto_nomina,
    cuenta_puc,
)


@pytest.mark.django_db
class TestNominaReglaContableConfigurado:
    def test_sin_cuenta_no_configurado(self):
        cc = CentroDeCostoFactory()
        concepto = concepto_nomina("SALARIO")
        regla = NominaReglaContable.objects.create(
            centro_costo=cc,
            bloque=BLOQUE_NOM,
            codigo_concepto="SALARIO",
            nomina_concepto=concepto,
            tipo_regla=TIPO_REGLA_DEVENGO,
            naturaleza="D",
            tercero_modo=TERCERO_EMPLEADO,
        )
        assert regla.configurado is False

    def test_completa_configurado(self):
        cc = CentroDeCostoFactory()
        cuenta = cuenta_puc()
        concepto = concepto_nomina("SALARIO")
        regla = NominaReglaContable.objects.create(
            centro_costo=cc,
            bloque=BLOQUE_NOM,
            codigo_concepto="SALARIO",
            nomina_concepto=concepto,
            tipo_regla=TIPO_REGLA_DEVENGO,
            cuenta_contable=cuenta,
            naturaleza="D",
            tercero_modo=TERCERO_EMPLEADO,
        )
        assert regla.configurado is True

    def test_contrapartida_solo_cuenta(self):
        cc = CentroDeCostoFactory()
        cuenta = cuenta_puc("dif")
        regla = NominaReglaContable.objects.create(
            centro_costo=cc,
            bloque=BLOQUE_NOM,
            codigo_concepto=CODIGO_CONTRAPARTIDA_DIFERENCIA,
            tipo_regla=TIPO_REGLA_CONTRAPARTIDA,
            cuenta_contable=cuenta,
        )
        assert regla.configurado is True

    def test_naturaleza_vacia_no_configurado(self):
        cc = CentroDeCostoFactory()
        cuenta = cuenta_puc()
        regla = NominaReglaContable.objects.create(
            centro_costo=cc,
            bloque=BLOQUE_NOM,
            codigo_concepto="X",
            tipo_regla=TIPO_REGLA_DEVENGO,
            cuenta_contable=cuenta,
            naturaleza="",
            tercero_modo=TERCERO_EMPLEADO,
        )
        assert regla.configurado is False
