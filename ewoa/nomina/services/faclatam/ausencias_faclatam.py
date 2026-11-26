"""
Ausencias, bonos y deducciones sindicales → accrued/deductions FacLatam.
"""

from __future__ import annotations

from typing import Any, Dict, List

from ewoa.nomina.services.faclatam.formato import formatear_numero_2dec


def volcar_ausencias_y_bonos_en_accrued(  # pylint: disable=too-many-arguments
    accrued: Dict[str, Any],
    *,
    work_disabilities: List[Dict[str, Any]],
    maternity_leave: List[Dict[str, Any]],
    paid_leave: List[Dict[str, Any]],
    non_paid_leave: List[Dict[str, Any]],
    bonuses: List[Dict[str, Any]],
) -> None:
    if work_disabilities:
        accrued["work_disabilities"] = [
            {
                "type": item["type"],
                "quantity": str(int(item.get("quantity") or 0)),
                "payment": formatear_numero_2dec(item["payment"]),
                "start_date": None,
                "end_date": None,
            }
            for item in work_disabilities
        ]
    if maternity_leave:
        accrued["maternity_leave"] = [
            {
                "start_date": None,
                "end_date": None,
                "quantity": str(int(item.get("quantity") or 0)),
                "payment": formatear_numero_2dec(item["payment"]),
            }
            for item in maternity_leave
        ]
    if paid_leave:
        accrued["paid_leave"] = [
            {
                "start_date": None,
                "end_date": None,
                "quantity": str(int(item.get("quantity") or 0)),
                "payment": formatear_numero_2dec(item["payment"]),
            }
            for item in paid_leave
        ]
    if non_paid_leave:
        accrued["non_paid_leave"] = [
            {
                "start_date": None,
                "end_date": None,
                "quantity": str(int(item.get("quantity") or 0)),
            }
            for item in non_paid_leave
        ]
    if bonuses:
        accrued["bonuses"] = [
            {
                "salary_bonus": (
                    formatear_numero_2dec(item["salary_bonus"])
                    if item.get("salary_bonus")
                    else None
                ),
                "non_salary_bonus": (
                    formatear_numero_2dec(item["non_salary_bonus"])
                    if item.get("non_salary_bonus")
                    else None
                ),
            }
            for item in bonuses
        ]


def volcar_sindicatos_en_deductions(
    deductions: Dict[str, Any],
    labor_unions: List[Dict[str, Any]],
) -> None:
    if not labor_unions:
        return
    deductions["labor_union"] = [
        {
            "percentage": formatear_numero_2dec(item.get("percentage") or 0),
            "deduction": formatear_numero_2dec(item["deduction"]),
        }
        for item in labor_unions
    ]
