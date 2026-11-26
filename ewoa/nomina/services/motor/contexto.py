from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from ewoa.nomina.models import (
    ContratoEmpleado,
    Empleado,
    NominaConcepto,
    NominaDetalle,
    NominaEncabezado,
)


def _clase_linea(linea: LineaCalculada) -> str:
    return linea.clase_linea or linea.concepto.clase


def _tipo_linea(linea: LineaCalculada) -> str:
    return linea.tipo_linea or linea.concepto.tipo


def neto_de_lineas(lineas: list[LineaCalculada]) -> tuple[Decimal, Decimal]:
    devengos = Decimal("0")
    deducciones = Decimal("0")
    for linea in lineas:
        if _clase_linea(linea) != NominaConcepto.Clase.EMPLEADO:
            continue
        if _tipo_linea(linea) == NominaConcepto.Tipo.DEVENGO:
            devengos += linea.valor
        elif _tipo_linea(linea) == NominaConcepto.Tipo.DEDUCCION:
            deducciones += linea.valor
    return devengos, deducciones


@dataclass
class LineaCalculada:
    concepto: NominaConcepto
    valor: Decimal
    es_novedad: bool = False
    cantidad: Decimal | None = None
    novedad_id: int | None = None
    excluir_plano_banco: bool = False
    nombre: str | None = None
    clase_linea: str | None = None
    tipo_linea: str | None = None


@dataclass
class NovedadMotor:
    concepto: NominaConcepto
    cantidad: Decimal | None = None
    valor_resuelto: Decimal | None = None
    fecha_inicio: date | None = None
    fecha_fin: date | None = None
    novedad_id: int | None = None


@dataclass
class ContextoLiquidacion:  # pylint: disable=too-many-instance-attributes
    empleado: Empleado
    contrato: ContratoEmpleado
    fecha_inicio: date
    fecha_fin: date
    encabezado: NominaEncabezado
    detalle: NominaDetalle
    valores_ley: dict[str, Decimal]
    conceptos: dict[str, NominaConcepto]
    exoneracion_114_1: bool
    salario_mensual: Decimal
    dias_base: Decimal = Decimal("30")
    dias_netos: Decimal = Decimal("0")
    dias_salario: Decimal = Decimal("0")
    salario_base_periodo: Decimal = Decimal("0")
    auxilio: Decimal = Decimal("0")
    devengado_salarial: Decimal = Decimal("0")
    ibc_empleado: Decimal = Decimal("0")
    ibc_tope_min: Decimal | None = None
    ibc_tope_max: Decimal | None = None
    uvt: Decimal | None = None
    lineas: list[LineaCalculada] = field(default_factory=list)
    novedades: list[NovedadMotor] = field(default_factory=list)
    novedades_ya_liquidadas: set[int] = field(default_factory=set)
    ausencias_pila: list | None = None
    subsanar_previas: list | None = None
    neto: Decimal = Decimal("0")
    bases: dict[str, Any] = field(default_factory=dict)

    def emitir(self, codigo: str, valor: Decimal, *, nombre: str | None = None) -> None:
        concepto = self.conceptos[codigo]
        if not concepto.activo or not concepto.emite_d2:
            return
        if concepto.clase != NominaConcepto.Clase.EMPLEADO:
            return
        self.lineas.append(
            LineaCalculada(concepto=concepto, valor=valor, nombre=nombre)
        )

    def emitir_costo(self, codigo: str, valor: Decimal) -> None:
        concepto = self.conceptos[codigo]
        if not concepto.activo:
            return
        self.lineas.append(LineaCalculada(concepto=concepto, valor=valor))

    def emitir_concepto(  # pylint: disable=too-many-arguments
        self,
        concepto: NominaConcepto,
        valor: Decimal,
        *,
        es_novedad: bool = False,
        cantidad: Decimal | None = None,
        novedad_id: int | None = None,
        excluir_plano_banco: bool = False,
    ) -> None:
        if not concepto.activo:
            return
        if concepto.clase != NominaConcepto.Clase.EMPLEADO:
            return
        self.lineas.append(
            LineaCalculada(
                concepto=concepto,
                valor=valor,
                es_novedad=es_novedad,
                cantidad=cantidad,
                novedad_id=novedad_id,
                excluir_plano_banco=excluir_plano_banco,
            )
        )
