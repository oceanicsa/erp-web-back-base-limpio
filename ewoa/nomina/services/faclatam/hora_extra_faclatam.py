"""
Mapeo códigos hora extra EWO → claves accrued FacLatam (IPC nomina_info_faclatam).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, Tuple

from ewoa.nomina.services.faclatam.formato import formatear_numero_2dec

# EWO novedad / liquidación → clave JSON + percentage type_overtime_surcharges
MAPEO_HORA_EXTRA_EWO: Dict[str, Tuple[str, int]] = {
    "HEDO": ("HEDs", 1),
    "HENO": ("HENs", 2),
    "HEDF": ("HRNs", 3),
    "HENF": ("HEDDFs", 4),
    "HODF": ("HRDDFs", 5),
    "HONF": ("HENDFs", 6),
    "RN": ("HRNDFs", 7),
}

CODIGOS_HORA_EXTRA_EWO = frozenset(MAPEO_HORA_EXTRA_EWO.keys())


def acumular_linea_hora_extra(
    acumulado: Dict[str, Dict[str, Any]],
    *,
    codigo: str,
    cantidad: Decimal | None,
    valor: Decimal,
) -> None:
    codigo = (codigo or "").strip().upper()
    mapping = MAPEO_HORA_EXTRA_EWO.get(codigo)
    if mapping is None:
        return
    clave, porcentaje = mapping
    bucket = acumulado.setdefault(
        clave,
        {
            "quantity": Decimal("0"),
            "payment": Decimal("0"),
            "percentage": porcentaje,
        },
    )
    if cantidad:
        bucket["quantity"] += Decimal(str(cantidad))
    bucket["payment"] += valor


def volcar_horas_extra_en_accrued(
    accrued: Dict[str, Any],
    acumulado: Dict[str, Dict[str, Any]],
    *,
    placeholder_time: str = "2021-03-01T18:00:00",
) -> None:
    for clave, datos in acumulado.items():
        qty = datos["quantity"]
        if qty <= 0 and datos["payment"] <= 0:
            continue
        item = {
            "start_time": placeholder_time,
            "end_time": "2021-03-01T19:00:00",
            "quantity": int(qty) if qty else 0,
            "percentage": datos["percentage"],
            "payment": formatear_numero_2dec(datos["payment"]),
        }
        if clave == "HENDFs":
            item["start_date"] = placeholder_time
            item["end_date"] = "2021-03-01T19:00:00"
        accrued[clave] = [item]
