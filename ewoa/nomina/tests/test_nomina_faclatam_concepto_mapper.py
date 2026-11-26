"""
Tests concepto_mapper NEL.
"""

from decimal import Decimal

from ewoa.nomina.services.faclatam.concepto_mapper import acumular_conceptos


class _Linea:
    def __init__(  # pylint: disable=too-many-arguments
        self,
        codigo,
        valor,
        cantidad=None,
        clase="devengo",
        salarial=False,
        tipo="devengo",
    ):
        self.codigo = codigo
        self.valor = Decimal(str(valor))
        self.cantidad = Decimal(str(cantidad)) if cantidad is not None else None
        self.clase = clase
        self.salarial = salarial
        self.tipo = tipo


def test_acumula_salario_y_deducciones():
    acc = acumular_conceptos(
        [
            _Linea("SALARIO", "1000000", "30"),
            _Linea("SALUD_EMP", "40000"),
            _Linea("PENSION_EMP", "40000"),
            _Linea("FSP", "1000"),
            _Linea("RETEFUENTE", "50000"),
        ]
    )
    assert acc.sueldo_trabajado == Decimal("1000000")
    assert acc.dias_trabajados == Decimal("30")
    assert acc.salud_empleado == Decimal("40000")
    assert acc.fsp == Decimal("1000")
    assert acc.retefuente == Decimal("50000")
    assert acc.codigos_sin_mapeo == []


def test_concepto_desconocido_en_lista_sin_mapeo():
    acc = acumular_conceptos([_Linea("RARO_XYZ", "100")])
    assert "RARO_XYZ" in acc.codigos_sin_mapeo


def test_acumula_comision_epctv_y_deducciones_extra():
    acc = acumular_conceptos(
        [
            _Linea("COMISION_VENTAS", "80000"),
            _Linea("EPCTV_PAGO_S", "10000"),
            _Linea("SANCION_PUBLICA", "5000", tipo="deduccion", clase="empleado"),
            _Linea("LIBRANZA_BANCO", "12000", tipo="deduccion", clase="empleado"),
        ]
    )
    assert acc.commissions[0]["commission"] == 80000
    assert acc.epctv["pago_s"] == 10000
    assert acc.sanctions_public == 5000
    assert len(acc.payroll_orders) == 1


def test_auxilio_transporte():
    acc = acumular_conceptos([_Linea("AUX_TRANSPORTE", "200000")])
    assert acc.auxilio_transporte == Decimal("200000")
