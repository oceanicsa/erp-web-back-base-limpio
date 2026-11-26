from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

DIAS_POR_ANIO = 15
TOPE_DINERO = 7
_DIAS_COMERCIALES = Decimal(360)
_CUATRO_DECIMALES = Decimal("0.0001")


def es_habil(dia: date, festivos: set[date]) -> bool:
    return dia.weekday() != 6 and dia not in festivos


def fecha_fin_disfrute(inicio: date, dias_habiles: int, festivos: set[date]) -> date:
    if dias_habiles < 1:
        raise ValueError("dias_habiles")
    vistos = 0
    dia = inicio
    while True:
        if es_habil(dia, festivos):
            vistos += 1
        if vistos == dias_habiles:
            return dia
        dia += timedelta(days=1)


def _aniversario(ingreso: date, anio: int) -> date:
    try:
        return date(anio, ingreso.month, ingreso.day)
    except ValueError:
        return date(anio, ingreso.month, ingreso.day - 1)


def anios_cumplidos(ingreso: date, al: date) -> int:
    if al < ingreso:
        return 0
    anios = al.year - ingreso.year
    if al < _aniversario(ingreso, ingreso.year + anios):
        anios -= 1
    return max(anios, 0)


def dias_disponibles(ingreso: date, al: date, tomados: int) -> int:
    return anios_cumplidos(ingreso, al) * DIAS_POR_ANIO - tomados


def inicio_anio_servicio(ingreso: date, al: date) -> date:
    """Primer día del año de servicio que contiene ``al``."""
    anios = anios_cumplidos(ingreso, al)
    if anios == 0:
        return ingreso
    return _aniversario(ingreso, ingreso.year + anios)


def fin_anio_servicio(ingreso: date, al: date) -> date:
    """Aniversario siguiente: el año de servicio llega hasta el día anterior."""
    anios = anios_cumplidos(ingreso, al)
    return _aniversario(ingreso, ingreso.year + anios + 1)


def _dia_30(dia: date) -> int:
    return min(dia.day, 30)


def dias_comerciales(desde: date, hasta: date) -> int:
    """Días 30/360. El mismo día cuenta 0; el día 31 cuenta como 30."""
    if hasta < desde:
        return 0
    return (
        (hasta.year - desde.year) * 360
        + (hasta.month - desde.month) * 30
        + (_dia_30(hasta) - _dia_30(desde))
    )


def dias_a_liquidar(ingreso: date, al: date, tomados) -> Decimal:
    """Años cumplidos por 15, más la fracción 30/360, menos lo tomado."""
    if al < ingreso:
        return Decimal("0")
    anios = anios_cumplidos(ingreso, al)
    span = dias_comerciales(inicio_anio_servicio(ingreso, al), al)
    bruto = Decimal(anios * DIAS_POR_ANIO)
    bruto += Decimal(DIAS_POR_ANIO) * Decimal(span) / _DIAS_COMERCIALES
    bruto -= Decimal(tomados)
    if bruto <= 0:
        return Decimal("0")
    return bruto.quantize(_CUATRO_DECIMALES, rounding=ROUND_HALF_UP)
