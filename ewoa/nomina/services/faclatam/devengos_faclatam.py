"""
Devengos especiales EWO → accrued FacLatam (IPC nomina_info_faclatam).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List

from ewoa.nomina.services.faclatam.formato import formatear_numero_2dec


def volcar_devengos_especiales_en_accrued(  # pylint: disable=too-many-arguments
    accrued: Dict[str, Any],
    *,
    cesantias_pago: Decimal,
    cesantias_intereses: Decimal,
    cesantias_pct: Decimal,
    prima_items: List[Dict[str, Any]],
    vacaciones_comunes: List[Dict[str, Any]],
    vacaciones_compensadas: List[Dict[str, Any]],
) -> None:
    if cesantias_pago > 0:
        accrued["severance"] = [
            {
                "payment": formatear_numero_2dec(cesantias_pago),
                "percentage": formatear_numero_2dec(cesantias_pct),
                "interest_payment": formatear_numero_2dec(cesantias_intereses),
            }
        ]
    if prima_items:
        accrued["service_bonus"] = [
            {
                "quantity": str(int(item.get("quantity") or 0)),
                "payment": formatear_numero_2dec(item["payment"]),
                "paymentNS": formatear_numero_2dec(item.get("payment_ns") or 0),
            }
            for item in prima_items
        ]
    if vacaciones_comunes:
        accrued["common_vacation"] = [
            {
                "start_date": None,
                "end_date": None,
                "quantity": str(int(v.get("quantity") or 0)),
                "payment": formatear_numero_2dec(v["payment"]),
            }
            for v in vacaciones_comunes
        ]
    if vacaciones_compensadas:
        accrued["paid_vacation"] = [
            {
                "start_date": None,
                "end_date": None,
                "quantity": str(int(v.get("quantity") or 0)),
                "payment": formatear_numero_2dec(v["payment"]),
            }
            for v in vacaciones_compensadas
        ]
