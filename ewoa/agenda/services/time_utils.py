from __future__ import annotations

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from ewoa.agenda.constants import TZ_BOGOTA


def tz_bogota() -> ZoneInfo:
    return ZoneInfo(TZ_BOGOTA)


def now_bogota() -> datetime:
    return datetime.now(tz_bogota())


def combine_local(fecha: date, hora: time) -> datetime:
    return datetime.combine(fecha, hora, tzinfo=tz_bogota())


def rangos_solapan(inicio_a: datetime, fin_a: datetime, inicio_b, fin_b) -> bool:
    return inicio_a < fin_b and inicio_b < fin_a


def cruzo_descanso(
    inicio: datetime,
    fin: datetime,
    desc_inicio: time | None,
    desc_fin: time | None,
) -> bool:
    if not desc_inicio or not desc_fin:
        return False
    d_ini = combine_local(inicio.date(), desc_inicio)
    d_fin = combine_local(inicio.date(), desc_fin)
    return rangos_solapan(inicio, fin, d_ini, d_fin)
