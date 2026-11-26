"""
Tests — NominaReglaContableService y catálogo.
"""

from __future__ import annotations

import pytest

from ewoa.common.tests.factories import CentroDeCostoFactory
from ewoa.contabilidad.constants.nomina_contabilidad import BLOQUE_NOM
from ewoa.contabilidad.errors.errores_nomina_regla_contable import (
    NominaReglaContableDatoRequeridoError,
    NominaReglaContablePermissionError,
)
from ewoa.contabilidad.models.nomina_regla_contable import NominaReglaContable
from ewoa.contabilidad.services.nomina_contabilidad_catalogo_service import (
    NominaContabilidadCatalogoService,
)
from ewoa.contabilidad.services.nomina_regla_contable_service import (
    NominaReglaContableService,
)
from ewoa.contabilidad.tests.nomina_contabilidad_helpers import (
    concepto_nomina,
    cuenta_puc,
    usuario_reglas_nomina,
)
from ewoa.nomina.models.concepto import NominaConcepto
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
class TestNominaReglaContableService:
    def test_permiso_ver_denegado(self):
        user = UserFactory()
        with pytest.raises(NominaReglaContablePermissionError):
            NominaReglaContableService.validar_permiso_ver(user)

    def test_permiso_ver_ok(self):
        user = usuario_reglas_nomina()
        NominaReglaContableService.validar_permiso_ver(user)

    def test_guardar_crea_regla(self):
        user = usuario_reglas_nomina()
        cc = CentroDeCostoFactory(activo=True)
        cuenta = cuenta_puc()
        concepto = concepto_nomina("HORAS_EXTRA")
        payload = {
            "centro_costo": cc.pk,
            "bloque": BLOQUE_NOM,
            "codigo_concepto": "HORAS_EXTRA",
            "nomina_concepto": concepto.pk,
            "tipo_regla": "devengo",
            "cuenta_contable": cuenta.pk,
            "naturaleza": "D",
            "tercero_modo": "empleado",
        }
        regla = NominaReglaContableService.guardar(user, payload)
        assert regla.pk
        assert regla.configurado

    def test_guardar_sin_campo_obligatorio(self):
        user = usuario_reglas_nomina()
        with pytest.raises(NominaReglaContableDatoRequeridoError):
            NominaReglaContableService.guardar(user, {"bloque": BLOQUE_NOM})

    def test_queryset_solo_pendientes(self):
        cc = CentroDeCostoFactory()
        concepto = concepto_nomina("COMISION")
        NominaReglaContableService.guardar(
            usuario_reglas_nomina(),
            {
                "centro_costo": cc.pk,
                "bloque": BLOQUE_NOM,
                "codigo_concepto": "COMISION",
                "nomina_concepto": concepto.pk,
                "tipo_regla": "devengo",
            },
        )
        pend = NominaReglaContableService.queryset_listado(solo_pendientes=True)
        assert pend.exists()

    def test_resumen_incluye_totales(self):
        CentroDeCostoFactory(activo=True)
        res = NominaReglaContableService.resumen()
        assert "total_reglas" in res
        assert "pendientes" in res
        assert res["reglas_esperadas_por_cc"] > 0

    def test_resumen_contrapartida_solo_cuenta_cuenta_configurada(self):
        from ewoa.contabilidad.constants.nomina_contabilidad import (
            CODIGO_CONTRAPARTIDA_DIFERENCIA,
            TIPO_REGLA_CONTRAPARTIDA,
        )

        cc = CentroDeCostoFactory(activo=True)
        cuenta = cuenta_puc("rcp")
        NominaReglaContable.objects.create(
            centro_costo=cc,
            bloque=BLOQUE_NOM,
            codigo_concepto=CODIGO_CONTRAPARTIDA_DIFERENCIA,
            tipo_regla=TIPO_REGLA_CONTRAPARTIDA,
            cuenta_contable=cuenta,
            naturaleza="",
            tercero_modo="",
        )
        res = NominaReglaContableService.resumen()
        assert res["configuradas"] >= 1


@pytest.mark.django_db
class TestNominaContabilidadCatalogo:
    def test_reglas_esperadas_incluye_contrapartida_por_bloque(self):
        esperadas = NominaContabilidadCatalogoService.reglas_esperadas()
        contrapartidas = [
            e for e in esperadas if e.codigo_concepto.startswith("__CONTRAPARTIDA")
        ]
        assert len(contrapartidas) == 3

    def test_bloque_para_codigo_icbf(self):
        from ewoa.contabilidad.constants.nomina_contabilidad import BLOQUE_PAR
        from ewoa.contabilidad.services.nomina_contabilidad_catalogo_service import (
            bloque_para_codigo,
        )

        c = concepto_nomina(
            "ICBF",
            tipo=NominaConcepto.Tipo.APORTE,
            clase=NominaConcepto.Clase.EMPLEADOR,
        )
        assert bloque_para_codigo("ICBF", c) == BLOQUE_PAR
