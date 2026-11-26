"""
Acumula conceptos calculados al formato intermedio para FacLatam.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, Iterable, List

from ewoa.nomina.models import NominaConceptoCalculado
from ewoa.nomina.services.faclatam.constants import (
    CODIGO_AFC,
    CODIGO_ANTICIPO_DEDUCIDO,
    CODIGO_ANTICIPO_NOMINA,
    CODIGO_APOYO_SOSTENIMIENTO,
    CODIGO_AUXILIO_NO_SALARIAL,
    CODIGO_AUXILIO_SALARIAL,
    CODIGO_BONIFICACION_NS,
    CODIGO_BONIFICACION_S,
    CODIGO_BONO_RETIRO,
    CODIGO_COMISION,
    CODIGO_COMPENSACION_EXTRAORDINARIA,
    CODIGO_COMPENSACION_ORDINARIA,
    CODIGO_COOPERATIVA,
    CODIGO_DED_MANUAL_NEL,
    CODIGO_DEDUCCION_SINDICATO,
    CODIGO_DEUDA,
    CODIGO_DOTACION,
    CODIGO_EDUCACION,
    CODIGO_EMBARGO_FISCAL,
    CODIGO_HUELGA_LEGAL,
    CODIGO_LIBRANZA,
    CODIGO_OTRA_DEDUCCION,
    CODIGO_OTRO_CONCEPTO_NS,
    CODIGO_OTRO_CONCEPTO_S,
    CODIGO_PAGO_TERCERO_DED,
    CODIGO_PAGO_TERCERO_DEV,
    CODIGO_PENSION_VOLUNTARIA,
    CODIGO_PLAN_COMPLEMENTARIO,
    CODIGO_REINTEGRO,
    CODIGO_SANCION_PRIVADA,
    CODIGO_SANCION_PUBLICA,
    CODIGO_TELETRABAJO,
    CODIGOS_EPCTV_FACLATAM,
    CODIGOS_LICENCIA_MATERNIDAD,
    CODIGOS_LICENCIA_NO_REMUNERADA,
    CODIGOS_LICENCIA_REMUNERADA,
    INCAPACIDAD_TIPO_FACLATAM,
    PREFIJO_CODIGO_BONO_FACLATAM,
    PREFIJO_CODIGO_COMISION,
    PREFIJO_LIBRANZA,
    PREFIJO_OTRO_DEVENGO,
)
from ewoa.nomina.services.faclatam.hora_extra_faclatam import (
    CODIGOS_HORA_EXTRA_EWO,
    acumular_linea_hora_extra,
)

_CLASES_EXCLUIDAS_NEL = frozenset({"empleador", "provision"})
_TIPOS_EXCLUIDOS_NEL = frozenset({"aporte", "provision"})


@dataclass
class ConceptosNelAcumulados:  # pylint: disable=too-many-instance-attributes
    dias_trabajados: Decimal = Decimal("0")
    sueldo_trabajado: Decimal = Decimal("0")
    auxilio_transporte: Decimal = Decimal("0")
    salud_empleado: Decimal = Decimal("0")
    pension_empleado: Decimal = Decimal("0")
    fsp: Decimal = Decimal("0")
    retefuente: Decimal = Decimal("0")
    horas_extra_faclatam: dict = field(default_factory=dict)
    cesantias_pago: Decimal = Decimal("0")
    cesantias_intereses: Decimal = Decimal("0")
    cesantias_pct: Decimal = Decimal("12")
    prima_items: List[Dict[str, Any]] = field(default_factory=list)
    vacaciones_comunes: List[Dict[str, Any]] = field(default_factory=list)
    vacaciones_compensadas: List[Dict[str, Any]] = field(default_factory=list)
    work_disabilities: List[Dict[str, Any]] = field(default_factory=list)
    maternity_leave: List[Dict[str, Any]] = field(default_factory=list)
    paid_leave: List[Dict[str, Any]] = field(default_factory=list)
    non_paid_leave: List[Dict[str, Any]] = field(default_factory=list)
    bonuses: List[Dict[str, Any]] = field(default_factory=list)
    labor_unions: List[Dict[str, Any]] = field(default_factory=list)
    commissions: List[Dict[str, Any]] = field(default_factory=list)
    epctv: Dict[str, Decimal] = field(default_factory=dict)
    compensacion_ordinaria: Decimal = Decimal("0")
    compensacion_extraordinaria: Decimal = Decimal("0")
    other_concepts: List[Dict[str, Any]] = field(default_factory=list)
    advances: List[Dict[str, Any]] = field(default_factory=list)
    endowment: Decimal = Decimal("0")
    withdrawal_bonus: Decimal = Decimal("0")
    third_party_payments_dev: List[Dict[str, Any]] = field(default_factory=list)
    sanctions_public: Decimal = Decimal("0")
    sanctions_private: Decimal = Decimal("0")
    payroll_orders: List[Dict[str, Any]] = field(default_factory=list)
    other_deductions: List[Dict[str, Any]] = field(default_factory=list)
    third_party_deductions: List[Dict[str, Any]] = field(default_factory=list)
    auxilio_salarial: Decimal = Decimal("0")
    auxilio_no_salarial: Decimal = Decimal("0")
    bonificacion_salarial: Decimal = Decimal("0")
    bonificacion_no_salarial: Decimal = Decimal("0")
    legal_strike_days: int = 0
    sustenance_support: Decimal = Decimal("0")
    telecommuting: Decimal = Decimal("0")
    voluntary_pension: Decimal = Decimal("0")
    afc: Decimal = Decimal("0")
    cooperative: Decimal = Decimal("0")
    tax_liens: Decimal = Decimal("0")
    supplementary_plan: Decimal = Decimal("0")
    education: Decimal = Decimal("0")
    debt: Decimal = Decimal("0")
    refund: Decimal = Decimal("0")
    anticipos_deducidos: List[Dict[str, Any]] = field(default_factory=list)
    codigos_sin_mapeo: List[str] = field(default_factory=list)


CODIGOS_DEVENGOS_CONOCIDOS = frozenset(
    {
        "SALARIO",
        "AUX_TRANSPORTE",
        "CESANTIAS",
        "INT_CESANTIAS",
        "PRIMA",
        "VACACIONES",
        "VACACIONES_DINERO",
        "INCAPACIDAD_COMUN",
        "INCAPACIDAD_LABORAL",
        "LICENCIA_MATERNIDAD",
        "LICENCIA_REMUNERADA",
        "LICENCIA_NO_REMUNERADA",
        "LICENCIA_LUTO",
        CODIGO_ANTICIPO_NOMINA,
        CODIGO_DOTACION,
        CODIGO_BONO_RETIRO,
        CODIGO_COMPENSACION_ORDINARIA,
        CODIGO_COMPENSACION_EXTRAORDINARIA,
        CODIGO_OTRO_CONCEPTO_S,
        CODIGO_OTRO_CONCEPTO_NS,
        CODIGO_PAGO_TERCERO_DEV,
        CODIGO_AUXILIO_SALARIAL,
        CODIGO_AUXILIO_NO_SALARIAL,
        CODIGO_BONIFICACION_S,
        CODIGO_BONIFICACION_NS,
        CODIGO_HUELGA_LEGAL,
        CODIGO_APOYO_SOSTENIMIENTO,
        CODIGO_TELETRABAJO,
        *CODIGOS_EPCTV_FACLATAM.keys(),
    }
)
CODIGOS_DEDUCCIONES_CONOCIDAS = frozenset(
    {
        "SALUD_EMP",
        "PENSION_EMP",
        "FSP",
        "RETEFUENTE",
        CODIGO_DEDUCCION_SINDICATO,
        CODIGO_SANCION_PUBLICA,
        CODIGO_SANCION_PRIVADA,
        CODIGO_LIBRANZA,
        CODIGO_OTRA_DEDUCCION,
        CODIGO_DED_MANUAL_NEL,
        CODIGO_PAGO_TERCERO_DED,
        CODIGO_PENSION_VOLUNTARIA,
        CODIGO_AFC,
        CODIGO_COOPERATIVA,
        CODIGO_EMBARGO_FISCAL,
        CODIGO_PLAN_COMPLEMENTARIO,
        CODIGO_EDUCACION,
        CODIGO_DEUDA,
        CODIGO_REINTEGRO,
        CODIGO_ANTICIPO_DEDUCIDO,
    }
)


def _cantidad_int(cantidad) -> int:
    if cantidad is None:
        return 0
    return int(Decimal(str(cantidad)))


def _es_bono_faclatam(codigo: str) -> bool:
    return codigo.startswith(PREFIJO_CODIGO_BONO_FACLATAM)


def _es_comision_faclatam(codigo: str) -> bool:
    return codigo == CODIGO_COMISION or codigo.startswith(PREFIJO_CODIGO_COMISION)


def _es_libranza_faclatam(codigo: str) -> bool:
    return codigo == CODIGO_LIBRANZA or codigo.startswith(f"{PREFIJO_LIBRANZA}_")


def _acumular_otro_concepto(acc, linea, valor: Decimal, codigo: str) -> None:
    salarial = codigo == CODIGO_OTRO_CONCEPTO_S or (
        codigo.startswith(PREFIJO_OTRO_DEVENGO)
        and bool(getattr(linea, "salarial", False))
    )
    if codigo == CODIGO_OTRO_CONCEPTO_NS:
        salarial = False
    acc.other_concepts.append(
        {
            "salarial": salarial,
            "valor": valor,
            "description": (getattr(linea, "nombre", None) or codigo)[:200],
        }
    )


def _acumular_bono(acc: ConceptosNelAcumulados, linea, valor: Decimal) -> None:
    salarial = bool(getattr(linea, "salarial", False))
    item: Dict[str, Any] = {}
    if salarial:
        item["salary_bonus"] = valor
        item["non_salary_bonus"] = None
    else:
        item["salary_bonus"] = None
        item["non_salary_bonus"] = valor
    acc.bonuses.append(item)


def acumular_conceptos(  # pylint: disable=too-many-branches,too-many-statements
    lineas: Iterable[NominaConceptoCalculado],
) -> ConceptosNelAcumulados:
    acc = ConceptosNelAcumulados()
    for linea in lineas:
        codigo = (linea.codigo or "").strip().upper()
        valor = Decimal(str(linea.valor or 0))
        clase = (getattr(linea, "clase", None) or "").strip().lower()
        tipo = (getattr(linea, "tipo", None) or "").strip().lower()
        if clase in _CLASES_EXCLUIDAS_NEL or tipo in _TIPOS_EXCLUIDOS_NEL:
            continue
        if valor == 0 and codigo not in CODIGOS_HORA_EXTRA_EWO:
            if (
                codigo not in CODIGOS_LICENCIA_NO_REMUNERADA
                and codigo != CODIGO_HUELGA_LEGAL
            ):
                continue
        if codigo == "SALARIO":
            acc.sueldo_trabajado += valor
            if linea.cantidad:
                acc.dias_trabajados += Decimal(str(linea.cantidad))
            continue
        if codigo == "AUX_TRANSPORTE":
            acc.auxilio_transporte += valor
            continue
        if codigo == "SALUD_EMP":
            acc.salud_empleado += valor
            continue
        if codigo == "PENSION_EMP":
            acc.pension_empleado += valor
            continue
        if codigo == "FSP":
            acc.fsp += valor
            continue
        if codigo == "RETEFUENTE":
            acc.retefuente += valor
            continue
        if codigo == CODIGO_DEDUCCION_SINDICATO:
            acc.labor_unions.append(
                {
                    "percentage": linea.cantidad or Decimal("0"),
                    "deduction": valor,
                }
            )
            continue
        if codigo in CODIGOS_HORA_EXTRA_EWO:
            acumular_linea_hora_extra(
                acc.horas_extra_faclatam,
                codigo=codigo,
                cantidad=linea.cantidad,
                valor=valor,
            )
            continue
        if codigo in INCAPACIDAD_TIPO_FACLATAM:
            acc.work_disabilities.append(
                {
                    "type": INCAPACIDAD_TIPO_FACLATAM[codigo],
                    "quantity": _cantidad_int(linea.cantidad) or 1,
                    "payment": valor,
                }
            )
            continue
        if codigo in CODIGOS_LICENCIA_MATERNIDAD:
            acc.maternity_leave.append(
                {
                    "quantity": _cantidad_int(linea.cantidad) or 1,
                    "payment": valor,
                }
            )
            continue
        if codigo in CODIGOS_LICENCIA_REMUNERADA:
            acc.paid_leave.append(
                {
                    "quantity": _cantidad_int(linea.cantidad) or 1,
                    "payment": valor,
                }
            )
            continue
        if codigo in CODIGOS_LICENCIA_NO_REMUNERADA:
            qty = _cantidad_int(linea.cantidad)
            if qty > 0:
                acc.non_paid_leave.append({"quantity": qty})
            continue
        if codigo == "CESANTIAS":
            acc.cesantias_pago += valor
            continue
        if codigo == "INT_CESANTIAS":
            acc.cesantias_intereses += valor
            continue
        if codigo == "PRIMA":
            acc.prima_items.append(
                {
                    "quantity": _cantidad_int(linea.cantidad) or 1,
                    "payment": valor,
                    "payment_ns": Decimal("0"),
                }
            )
            continue
        if codigo == "VACACIONES_DINERO":
            acc.vacaciones_compensadas.append(
                {"quantity": _cantidad_int(linea.cantidad), "payment": valor}
            )
            continue
        if codigo == "VACACIONES":
            acc.vacaciones_comunes.append(
                {"quantity": _cantidad_int(linea.cantidad), "payment": valor}
            )
            continue
        if _es_bono_faclatam(codigo):
            _acumular_bono(acc, linea, valor)
            continue
        if _es_comision_faclatam(codigo):
            acc.commissions.append({"commission": valor})
            continue
        if codigo in CODIGOS_EPCTV_FACLATAM:
            clave = CODIGOS_EPCTV_FACLATAM[codigo]
            acc.epctv[clave] = acc.epctv.get(clave, Decimal("0")) + valor
            continue
        if codigo == CODIGO_COMPENSACION_ORDINARIA:
            acc.compensacion_ordinaria += valor
            continue
        if codigo == CODIGO_COMPENSACION_EXTRAORDINARIA:
            acc.compensacion_extraordinaria += valor
            continue
        if codigo == CODIGO_ANTICIPO_NOMINA:
            acc.advances.append({"advance": valor})
            continue
        if codigo == CODIGO_DOTACION:
            acc.endowment += valor
            continue
        if codigo == CODIGO_BONO_RETIRO:
            acc.withdrawal_bonus += valor
            continue
        if codigo == CODIGO_PAGO_TERCERO_DEV:
            acc.third_party_payments_dev.append({"third_party_payment": valor})
            continue
        if codigo in (
            CODIGO_OTRO_CONCEPTO_S,
            CODIGO_OTRO_CONCEPTO_NS,
        ) or codigo.startswith(PREFIJO_OTRO_DEVENGO):
            _acumular_otro_concepto(acc, linea, valor, codigo)
            continue
        if codigo == CODIGO_SANCION_PUBLICA:
            acc.sanctions_public += valor
            continue
        if codigo == CODIGO_SANCION_PRIVADA:
            acc.sanctions_private += valor
            continue
        if _es_libranza_faclatam(codigo):
            acc.payroll_orders.append(
                {
                    "description": (getattr(linea, "nombre", None) or codigo)[:200],
                    "deduction": valor,
                }
            )
            continue
        if codigo in (CODIGO_OTRA_DEDUCCION, CODIGO_DED_MANUAL_NEL):
            acc.other_deductions.append({"other_deduction": valor})
            continue
        if codigo == CODIGO_PAGO_TERCERO_DED:
            acc.third_party_deductions.append({"third_party_payment": valor})
            continue
        if codigo == CODIGO_AUXILIO_SALARIAL:
            acc.auxilio_salarial += valor
            continue
        if codigo == CODIGO_AUXILIO_NO_SALARIAL:
            acc.auxilio_no_salarial += valor
            continue
        if codigo == CODIGO_BONIFICACION_S:
            acc.bonificacion_salarial += valor
            continue
        if codigo == CODIGO_BONIFICACION_NS:
            acc.bonificacion_no_salarial += valor
            continue
        if codigo == CODIGO_HUELGA_LEGAL:
            acc.legal_strike_days += _cantidad_int(linea.cantidad) or 1
            continue
        if codigo == CODIGO_APOYO_SOSTENIMIENTO:
            acc.sustenance_support += valor
            continue
        if codigo == CODIGO_TELETRABAJO:
            acc.telecommuting += valor
            continue
        if codigo == CODIGO_PENSION_VOLUNTARIA:
            acc.voluntary_pension += valor
            continue
        if codigo == CODIGO_AFC:
            acc.afc += valor
            continue
        if codigo == CODIGO_COOPERATIVA:
            acc.cooperative += valor
            continue
        if codigo == CODIGO_EMBARGO_FISCAL:
            acc.tax_liens += valor
            continue
        if codigo == CODIGO_PLAN_COMPLEMENTARIO:
            acc.supplementary_plan += valor
            continue
        if codigo == CODIGO_EDUCACION:
            acc.education += valor
            continue
        if codigo == CODIGO_DEUDA:
            acc.debt += valor
            continue
        if codigo == CODIGO_REINTEGRO:
            acc.refund += valor
            continue
        if codigo == CODIGO_ANTICIPO_DEDUCIDO:
            acc.anticipos_deducidos.append({"advance": valor})
            continue
        if codigo not in CODIGOS_DEVENGOS_CONOCIDOS.union(
            CODIGOS_DEDUCCIONES_CONOCIDAS
        ):
            acc.codigos_sin_mapeo.append(codigo)
    return acc
