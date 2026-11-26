"""
Tests — catálogo contabilidad nómina (complemento).
"""

import pytest

from ewoa.common.tests.factories import CentroDeCostoFactory
from ewoa.contabilidad.constants.nomina_contabilidad import BLOQUE_NOM
from ewoa.contabilidad.services.nomina_contabilidad_catalogo_service import (
    NominaContabilidadCatalogoService,
    tipos_regla_para_concepto,
)
from ewoa.contabilidad.tests.nomina_contabilidad_helpers import concepto_nomina
from ewoa.nomina.models.concepto import NominaConcepto


@pytest.mark.django_db
def test_total_esperado_escala_con_cc():
    CentroDeCostoFactory(activo=True)
    CentroDeCostoFactory(activo=True)
    n = NominaContabilidadCatalogoService.total_esperado_por_cc()
    por_cc = len(NominaContabilidadCatalogoService.reglas_esperadas())
    assert n == 2 * por_cc


@pytest.mark.django_db
def test_tipos_regla_deduccion_en_nom():
    concepto_nomina(
        "SALUD_EMP",
        tipo=NominaConcepto.Tipo.DEDUCCION,
    )
    tipos = tipos_regla_para_concepto("SALUD_EMP", BLOQUE_NOM)
    assert tipos == ["deduccion"]
