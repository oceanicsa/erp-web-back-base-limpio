"""
Tests — MotorReglasNomina.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ewoa.common.tests.factories import CentroDeCostoFactory
from ewoa.contabilidad.constants.nomina_contabilidad import (
    BLOQUE_NOM,
    BLOQUE_PAR,
    BLOQUE_PRV,
    CODIGO_CONTRAPARTIDA_DIFERENCIA,
    TERCERO_EMPLEADO,
    TERCERO_ENTIDAD,
    TIPO_REGLA_CONTRAPARTIDA,
    TIPO_REGLA_DEDUCCION,
    TIPO_REGLA_DEVENGO,
)
from ewoa.contabilidad.services.motor_reglas_contables.nomina_reglas import (
    MotorReglasNomina,
    _split_debito_credito,
)
from ewoa.contabilidad.services.nomina_contabilidad_catalogo_service import (
    bloque_para_codigo,
    tipos_regla_para_concepto,
)
from ewoa.contabilidad.tests.nomina_contabilidad_helpers import (
    concepto_nomina,
    cuenta_puc,
    nomina_liquidada_con_lineas,
    regla_contable,
    reglas_nom_cuadre_basico,
)
from ewoa.nomina.models.concepto import NominaConcepto
from ewoa.nomina.models.liquidacion import (
    EstadoNominaChoices,
    NominaConceptoCalculado,
    NominaDetalle,
)
from ewoa.nomina.tests.factories import EmpleadoFactory


@pytest.mark.django_db
class TestSplitDebitoCredito:
    def test_debito(self):
        d, c = _split_debito_credito(Decimal("100"), "D")
        assert d == Decimal("100")
        assert c == Decimal("0")

    def test_credito(self):
        d, c = _split_debito_credito(Decimal("50"), "C")
        assert d == Decimal("0")
        assert c == Decimal("50")


@pytest.mark.django_db
class TestBloqueCatalogo:
    def test_sena_parafiscal(self):
        c = NominaConcepto(codigo="SENA", tipo="aporte", clase="empleador")
        assert bloque_para_codigo("SENA", c) == BLOQUE_PAR

    def test_cesantias_provision(self):
        c = NominaConcepto(codigo="CESANTIAS", tipo="provision", clase="provision")
        assert bloque_para_codigo("CESANTIAS", c) == BLOQUE_PRV

    def test_salario_nomina(self):
        c = NominaConcepto(
            codigo="SALARIO",
            tipo=NominaConcepto.Tipo.DEVENGO,
            clase=NominaConcepto.Clase.EMPLEADO,
        )
        assert bloque_para_codigo("SALARIO", c) == BLOQUE_NOM

    def test_tipos_prv_doble(self):
        tipos = tipos_regla_para_concepto("CESANTIAS", BLOQUE_PRV)
        assert tipos == ["gasto", "provision"]

    def test_tipos_par_doble(self):
        tipos = tipos_regla_para_concepto("SENA", BLOQUE_PAR)
        assert tipos == ["gasto", "por_pagar"]


@pytest.mark.django_db
class TestMotorReglasNomina:
    def test_sin_centro_costo_pendiente(self):
        enc, det, _ = nomina_liquidada_con_lineas()
        NominaDetalle.objects.filter(pk=det.pk).update(centro_costo=None)
        motor = MotorReglasNomina.generar(enc)
        assert any(p["tipo"] == "sin_cc" for p in motor.pendientes)

    def test_sin_reglas_pendiente(self):
        enc, _, _ = nomina_liquidada_con_lineas()
        motor = MotorReglasNomina.generar(enc)
        assert motor.pendientes
        assert not motor.bloques.get(BLOQUE_NOM)

    def test_con_reglas_genera_lineas(self):
        debe = cuenta_puc("001")
        haber = cuenta_puc("002")
        enc, _, cc = nomina_liquidada_con_lineas(
            lineas=[
                ("SALARIO", Decimal("1000000")),
                ("SALUD_EMP", Decimal("1000000")),
            ],
        )
        reglas_nom_cuadre_basico(cc, debe, haber)
        motor = MotorReglasNomina.generar(enc)
        lineas = motor.bloques.get(BLOQUE_NOM, [])
        assert len(lineas) >= 2
        assert motor.diferencia.get(BLOQUE_NOM, Decimal("1")) == Decimal("0")

    def test_descuadre_aplica_contrapartida(self):
        debe = cuenta_puc("010")
        enc, _, cc = nomina_liquidada_con_lineas(
            lineas=[("SALARIO", Decimal("1000"))],
        )
        concepto = NominaConcepto.objects.get(codigo="SALARIO")
        dif = cuenta_puc("011")
        regla_contable(
            cc,
            bloque=BLOQUE_NOM,
            codigo="SALARIO",
            tipo_regla="devengo",
            cuenta=debe,
            naturaleza="D",
            tercero_modo="empleado",
            concepto=concepto,
        )
        regla_contable(
            cc,
            bloque=BLOQUE_NOM,
            codigo=CODIGO_CONTRAPARTIDA_DIFERENCIA,
            tipo_regla="contrapartida",
            cuenta=dif,
            naturaleza="C",
            tercero_modo="empleado",
        )
        motor = MotorReglasNomina.generar(enc)
        assert motor.diferencia[BLOQUE_NOM] == Decimal("0")
        assert any(
            ln.codigo_concepto == CODIGO_CONTRAPARTIDA_DIFERENCIA
            for ln in motor.bloques[BLOQUE_NOM]
        )

    def test_valor_cero_ignorado(self):
        debe = cuenta_puc("020")
        haber = cuenta_puc("021")
        enc, _, cc = nomina_liquidada_con_lineas(
            lineas=[
                ("SALARIO", Decimal("0")),
                ("SALUD_EMP", Decimal("500")),
            ],
        )
        reglas_nom_cuadre_basico(cc, debe, haber)
        motor = MotorReglasNomina.generar(enc)
        codigos = {ln.codigo_concepto for ln in motor.bloques.get(BLOQUE_NOM, [])}
        assert "SALARIO" not in codigos

    def test_contrapartida_por_centro_costo(self):
        """
        Dos CC con líneas en un solo concepto cada uno: contrapartida por CC.
        """
        cc1 = CentroDeCostoFactory(activo=True)
        cc2 = CentroDeCostoFactory(activo=True)
        enc, _, _ = nomina_liquidada_con_lineas(
            cc=cc1,
            lineas=[("SALARIO", Decimal("200"))],
        )
        emp2 = EmpleadoFactory(activo=True)
        det2 = NominaDetalle.objects.create(
            encabezado=enc,
            empleado=emp2,
            estado=EstadoNominaChoices.LIQUIDADA,
            centro_costo=cc2,
            neto=Decimal("0"),
        )
        c_salud = concepto_nomina(
            "SALUD_EMP",
            tipo=NominaConcepto.Tipo.DEDUCCION,
        )
        NominaConceptoCalculado.objects.create(
            detalle=det2,
            concepto=c_salud,
            codigo="SALUD_EMP",
            nombre=c_salud.nombre,
            tipo=c_salud.tipo,
            clase=c_salud.clase,
            valor=Decimal("200"),
        )
        cuenta = cuenta_puc("mcc")
        contrap = cuenta_puc("mccd")
        c_sal = concepto_nomina("SALARIO")
        regla_contable(
            cc1,
            bloque=BLOQUE_NOM,
            codigo="SALARIO",
            tipo_regla=TIPO_REGLA_DEVENGO,
            cuenta=cuenta,
            naturaleza="D",
            tercero_modo=TERCERO_EMPLEADO,
            concepto=c_sal,
        )
        regla_contable(
            cc1,
            bloque=BLOQUE_NOM,
            codigo=CODIGO_CONTRAPARTIDA_DIFERENCIA,
            tipo_regla=TIPO_REGLA_CONTRAPARTIDA,
            cuenta=contrap,
            naturaleza="C",
            tercero_modo=TERCERO_EMPLEADO,
        )
        regla_contable(
            cc2,
            bloque=BLOQUE_NOM,
            codigo="SALUD_EMP",
            tipo_regla=TIPO_REGLA_DEDUCCION,
            cuenta=cuenta,
            naturaleza="C",
            tercero_modo=TERCERO_ENTIDAD,
            concepto=c_salud,
        )
        regla_contable(
            cc2,
            bloque=BLOQUE_NOM,
            codigo=CODIGO_CONTRAPARTIDA_DIFERENCIA,
            tipo_regla=TIPO_REGLA_CONTRAPARTIDA,
            cuenta=contrap,
            naturaleza="D",
            tercero_modo=TERCERO_EMPLEADO,
        )
        motor = MotorReglasNomina.generar(enc)
        lineas_cp = [
            ln
            for ln in motor.bloques[BLOQUE_NOM]
            if ln.codigo_concepto == CODIGO_CONTRAPARTIDA_DIFERENCIA
        ]
        assert len(lineas_cp) == 2
        assert {ln.centro_costo_id for ln in lineas_cp} == {cc1.pk, cc2.pk}
        assert motor.diferencia[BLOQUE_NOM] == Decimal("0")
