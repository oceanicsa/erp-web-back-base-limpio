"""
Devengos/deducciones adicionales IPC → FacLatam (comisiones, EPCTV, etc.).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List

from ewoa.nomina.services.faclatam.formato import formatear_numero_2dec


def volcar_devengos_extra_en_accrued(  # pylint: disable=too-many-arguments
    accrued: Dict[str, Any],
    *,
    commissions: List[Dict[str, Any]],
    epctv: Dict[str, Decimal],
    compensacion_ordinaria: Decimal,
    compensacion_extraordinaria: Decimal,
    other_concepts: List[Dict[str, Any]],
    advances: List[Dict[str, Any]],
    endowment: Decimal,
    withdrawal_bonus: Decimal,
    third_party_payments: List[Dict[str, Any]],
) -> None:
    if commissions:
        accrued["commissions"] = [
            {"commission": formatear_numero_2dec(item["commission"])}
            for item in commissions
        ]
    if any(epctv.get(k, 0) > 0 for k in epctv):
        accrued["epctv_bonuses"] = [
            {
                "paymentS": formatear_numero_2dec(epctv.get("pago_s") or 0),
                "paymentNS": formatear_numero_2dec(epctv.get("pago_ns") or 0),
                "salary_food_payment": formatear_numero_2dec(epctv.get("alim_s") or 0),
                "non_salary_food_payment": formatear_numero_2dec(
                    epctv.get("alim_ns") or 0
                ),
            }
        ]
    if compensacion_ordinaria > 0 or compensacion_extraordinaria > 0:
        accrued["compensations"] = [
            {
                "ordinary_compensation": formatear_numero_2dec(compensacion_ordinaria),
                "extraordinary_compensation": formatear_numero_2dec(
                    compensacion_extraordinaria
                ),
            }
        ]
    if other_concepts:
        accrued["other_concepts"] = [
            {
                "salary_concept": (
                    formatear_numero_2dec(item["valor"])
                    if item.get("salarial")
                    else None
                ),
                "non_salary_concept": (
                    formatear_numero_2dec(item["valor"])
                    if not item.get("salarial")
                    else None
                ),
                "description_concept": item.get("description") or "",
            }
            for item in other_concepts
        ]
    if advances:
        accrued["advances"] = [
            {"advance": formatear_numero_2dec(item["advance"])} for item in advances
        ]
    if endowment > 0:
        accrued["endowment"] = formatear_numero_2dec(endowment)
    if withdrawal_bonus > 0:
        accrued["withdrawal_bonus"] = formatear_numero_2dec(withdrawal_bonus)
    if third_party_payments:
        accrued["third_party_payments"] = [
            {"third_party_payment": formatear_numero_2dec(item["third_party_payment"])}
            for item in third_party_payments
        ]


def volcar_deducciones_extra_en_deductions(  # pylint: disable=too-many-arguments
    deductions: Dict[str, Any],
    *,
    sanctions_public: Decimal,
    sanctions_private: Decimal,
    payroll_orders: List[Dict[str, Any]],
    other_deductions: List[Dict[str, Any]],
    third_party_deductions: List[Dict[str, Any]],
) -> None:
    if sanctions_public > 0 or sanctions_private > 0:
        deductions["sanctions"] = [
            {
                "public_sanction": formatear_numero_2dec(sanctions_public),
                "private_sanction": formatear_numero_2dec(sanctions_private),
            }
        ]
    if payroll_orders:
        deductions["orders"] = [
            {
                "description": item.get("description") or "",
                "deduction": formatear_numero_2dec(item["deduction"]),
            }
            for item in payroll_orders
        ]
    if other_deductions:
        deductions["other_deductions"] = [
            {
                "other_deduction": formatear_numero_2dec(item["other_deduction"]),
            }
            for item in other_deductions
        ]
    if third_party_deductions:
        deductions["third_party_payments"] = [
            {"third_party_payment": formatear_numero_2dec(item["third_party_payment"])}
            for item in third_party_deductions
        ]
