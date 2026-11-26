"""
Volcado FacLatam — bloque IPC restante (auxilios, huelga, deducciones varias).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List

from ewoa.nomina.services.faclatam.formato import formatear_numero_2dec


def volcar_ipc_restante_en_accrued(  # pylint: disable=too-many-arguments
    accrued: Dict[str, Any],
    *,
    auxilio_salarial: Decimal,
    auxilio_no_salarial: Decimal,
    bonificacion_salarial: Decimal,
    bonificacion_no_salarial: Decimal,
    legal_strike_days: int,
    sustenance_support: Decimal,
    telecommuting: Decimal,
) -> None:
    if auxilio_salarial > 0 or auxilio_no_salarial > 0:
        accrued["aid"] = [
            {
                "salary_assistance": (
                    formatear_numero_2dec(auxilio_salarial)
                    if auxilio_salarial > 0
                    else None
                ),
                "non_salary_assistance": (
                    formatear_numero_2dec(auxilio_no_salarial)
                    if auxilio_no_salarial > 0
                    else None
                ),
            }
        ]
    if bonificacion_salarial > 0 or bonificacion_no_salarial > 0:
        extra = accrued.get("bonuses") or []
        extra.append(
            {
                "salary_bonus": (
                    formatear_numero_2dec(bonificacion_salarial)
                    if bonificacion_salarial > 0
                    else None
                ),
                "non_salary_bonus": (
                    formatear_numero_2dec(bonificacion_no_salarial)
                    if bonificacion_no_salarial > 0
                    else None
                ),
            }
        )
        accrued["bonuses"] = extra
    if legal_strike_days > 0:
        accrued["legal_strike"] = [
            {
                "start_date": None,
                "end_date": None,
                "quantity": str(legal_strike_days),
            }
        ]
    if sustenance_support > 0:
        accrued["sustenance_support"] = formatear_numero_2dec(sustenance_support)
    if telecommuting > 0:
        accrued["telecommuting"] = formatear_numero_2dec(telecommuting)


def volcar_ipc_restante_en_deductions(  # pylint: disable=too-many-arguments
    deductions: Dict[str, Any],
    *,
    voluntary_pension: Decimal,
    afc: Decimal,
    cooperative: Decimal,
    tax_liens: Decimal,
    supplementary_plan: Decimal,
    education: Decimal,
    debt: Decimal,
    refund: Decimal,
    anticipos_deducidos: List[Dict[str, Any]],
) -> None:
    if voluntary_pension > 0:
        deductions["voluntary_pension"] = formatear_numero_2dec(voluntary_pension)
    if afc > 0:
        deductions["afc"] = formatear_numero_2dec(afc)
    if cooperative > 0:
        deductions["cooperative"] = formatear_numero_2dec(cooperative)
    if tax_liens > 0:
        deductions["tax_liens"] = formatear_numero_2dec(tax_liens)
    if supplementary_plan > 0:
        deductions["supplementary_plan"] = formatear_numero_2dec(supplementary_plan)
    if education > 0:
        deductions["education"] = formatear_numero_2dec(education)
    if debt > 0:
        deductions["debt"] = formatear_numero_2dec(debt)
    if refund > 0:
        deductions["refund"] = formatear_numero_2dec(refund)
    if anticipos_deducidos:
        prev = deductions.get("advances") or []
        prev.extend(
            {"advance": formatear_numero_2dec(item["advance"])}
            for item in anticipos_deducidos
        )
        deductions["advances"] = prev
