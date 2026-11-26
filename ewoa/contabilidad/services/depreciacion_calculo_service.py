"""
Cálculo puro de cuotas de depreciación (sin persistencia ni permisos).

Fórmulas v1
-----------
**Línea recta (RN-04):** ``(valor_inicial - valor_residual) / vida_util_meses``
    - Cuota constante por mes.
    - En el último mes se ajusta para no bajar del valor residual (RN-06).

**Saldos decrecientes (RN-05):** tasa mensual ``d`` y cuota ``valor_libros × d``

    ``d = 1 - (V_r / V_i) ^ (1 / n)``

    donde ``n`` es la vida útil en meses, ``V_i`` valor inicial y ``V_r`` residual.
    Si ``V_r = 0``, la raíz degenera (``d → 1``); se usa ``d = 1 / n`` (equivalente
  mensual uniforme sobre el valor en libros).

    La cuota nunca lleva el valor en libros por debajo del residual (RN-06).

Punto de entrada: ``calcular_cuota_mes`` y ``proyectar_tabla_depreciacion``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from ewoa.contabilidad.services.depreciacion_constants import MetodoDepreciacionChoices

_SEIS = Decimal("0.000001")


@dataclass(frozen=True)
class ParamsCuotaDepreciacion:
    """
    Parámetros para calcular la cuota de un mes.

    Agrupa los inputs del despachador ``calcular_cuota_mes`` para no repetir
    6 kwargs en preview, guardado y proyección.
    """

    metodo: int
    valor_inicial: Decimal
    valor_residual: Decimal
    vida_util_meses: int
    valor_libros: Decimal
    meses_depreciados: int = 0

    @classmethod
    def from_activo(
        cls,
        activo: Any,
        *,
        valor_libros: Decimal | None = None,
        meses_depreciados: int | None = None,
    ) -> ParamsCuotaDepreciacion:
        """Construye el DTO desde un ``ActivoFijoDepreciacion`` (o duck-type)."""
        return cls(
            metodo=int(activo.metodo_depreciacion),
            valor_inicial=activo.valor_inicial,
            valor_residual=activo.valor_residual,
            vida_util_meses=int(activo.vida_util_meses),
            valor_libros=(
                valor_libros if valor_libros is not None else activo.valor_libros
            ),
            meses_depreciados=(
                meses_depreciados
                if meses_depreciados is not None
                else int(activo.meses_depreciados)
            ),
        )


def _redondear(valor: Decimal) -> Decimal:
    return valor.quantize(_SEIS, rounding=ROUND_HALF_UP)


def _activo_fijo_sin_vida_util(vida_util_meses: int) -> bool:
    """True si no hay meses de vida útil válidos para depreciar."""
    return vida_util_meses <= 0


def _activo_fijo_sin_valor_para_depreciar(
    *,
    valor_inicial: Decimal,
    valor_residual: Decimal,
) -> bool:
    """
    True si no queda base depreciable:

    - costo de adquisición inválido (``V_i ≤ 0``), o
    - residual ya cubre o supera el costo (``V_r ≥ V_i``).
    """
    return valor_inicial <= 0 or valor_residual >= valor_inicial


def _activo_fijo_sin_valor_residual(valor_residual: Decimal) -> bool:
    """True si el residual es cero o negativo (caso degenerado de la fórmula)."""
    return valor_residual <= 0


def _tasa_uniforme_mensual(vida_util_meses: int) -> Decimal:
    """
    Fallback cuando ``V_r = 0``: ``d = 1 / n``.

    Evita que la fórmula geométrica colapse a ``d = 1`` (100 % el primer mes).
    """
    return Decimal("1") / Decimal(vida_util_meses)


def _activo_fijo_sin_restante_hasta_residual(
    *,
    valor_libros: Decimal,
    valor_residual: Decimal,
) -> bool:
    """True si el valor en libros ya está en o bajo el residual (nada que depreciar)."""
    return valor_libros <= valor_residual


def _es_ultimo_mes_depreciacion(
    *,
    meses_depreciados: int,
    vida_util_meses: int,
) -> bool:
    """True si el mes actual es el último de la vida útil (índice 0-based)."""
    return meses_depreciados + 1 >= vida_util_meses


def tasa_saldos_decrecientes_mensual(
    *,
    valor_inicial: Decimal,
    valor_residual: Decimal,
    vida_util_meses: int,
) -> Decimal:
    """
    Calcula la tasa mensual ``d`` del método de saldos decrecientes (RN-05).

    Cada mes la cuota será ``valor_en_libros × d``. La tasa se elige para que,
    tras ``n`` meses, el valor en libros se acerque al residual ``V_r``.

    Fórmula (caso normal, residual > 0)::

        d = 1 - (V_r / V_i) ^ (1 / n)

    donde:
        - ``V_i`` = valor_inicial (costo de adquisición),
        - ``V_r`` = valor_residual (piso en libros al final de la vida útil),
        - ``n``  = vida_util_meses.

    Casos especiales:
        - Sin vida útil o sin base depreciable → ``d = 0``.
        - Residual ≤ 0 → la raíz ``(0 / V_i)^(1/n)`` da 0 y ``d`` sería 1
          (depreciaría todo el primer mes). Se usa entonces ``d = 1 / n``
          (tasa uniforme sobre el valor en libros).

    Returns:
        Tasa mensual ``d`` redondeada a 6 decimales, o ``0`` si no aplica.
    """
    if _activo_fijo_sin_vida_util(vida_util_meses):
        return Decimal("0")
    if _activo_fijo_sin_valor_para_depreciar(
        valor_inicial=valor_inicial,
        valor_residual=valor_residual,
    ):
        return Decimal("0")
    if _activo_fijo_sin_valor_residual(valor_residual):
        return _tasa_uniforme_mensual(vida_util_meses)

    ratio = float(valor_residual / valor_inicial)
    exponent = 1.0 / vida_util_meses
    tasa = 1.0 - math.pow(ratio, exponent)
    if tasa <= 0:
        return Decimal("0")
    return _redondear(Decimal(str(tasa)))


def cuota_linea_recta(
    *,
    valor_inicial: Decimal,
    valor_residual: Decimal,
    vida_util_meses: int,
    valor_libros: Decimal,
    meses_depreciados: int,
) -> Decimal:
    """
    Cuota mensual por línea recta (RN-04).

    ``cuota_base = remanente / meses_restantes`` donde
    ``remanente = valor_libros - valor_residual`` y
    ``meses_restantes = vida_util_meses - meses_depreciados``.
    En el último mes se toma el restante hasta el residual (RN-06).
    Al inicio (meses_depreciados=0) equivale a ``(V_i - V_r) / n``.
    """
    if _activo_fijo_sin_vida_util(vida_util_meses):
        return Decimal("0")
    if _activo_fijo_sin_valor_para_depreciar(
        valor_inicial=valor_inicial,
        valor_residual=valor_residual,
    ):
        return Decimal("0")

    restante = _redondear(valor_libros - valor_residual)
    if restante <= 0:
        return Decimal("0")

    meses_restantes = vida_util_meses - meses_depreciados
    if meses_restantes <= 0:
        return Decimal("0")

    # Recalcula sobre el remanente y los meses pendientes (incluye cambio de vida útil).
    cuota_base = _redondear(restante / Decimal(meses_restantes))

    # Último mes: absorbe remanente de redondeo sin superar el residual.
    if _es_ultimo_mes_depreciacion(
        meses_depreciados=meses_depreciados,
        vida_util_meses=vida_util_meses,
    ):
        return restante
    return _redondear(min(cuota_base, restante))


def cuota_saldos_decrecientes(
    *,
    valor_inicial: Decimal,
    valor_residual: Decimal,
    vida_util_meses: int,
    valor_libros: Decimal,
) -> Decimal:
    """
    Cuota mensual por saldos decrecientes.

    Aplica ``valor_libros × d`` con ``d`` de ``tasa_saldos_decrecientes_mensual``.
    """
    if _activo_fijo_sin_restante_hasta_residual(
        valor_libros=valor_libros,
        valor_residual=valor_residual,
    ):
        return Decimal("0")
    tasa = tasa_saldos_decrecientes_mensual(
        valor_inicial=valor_inicial,
        valor_residual=valor_residual,
        vida_util_meses=vida_util_meses,
    )
    cuota = _redondear(valor_libros * tasa)
    max_cuota = _redondear(valor_libros - valor_residual)
    if cuota <= 0 and max_cuota > 0:
        return max_cuota
    return _redondear(min(cuota, max_cuota))


def calcular_cuota_mes(params: ParamsCuotaDepreciacion) -> Decimal:
    """Despacha al método de depreciación indicado en ``params.metodo``."""
    if params.metodo == MetodoDepreciacionChoices.LINEA_RECTA:
        return cuota_linea_recta(
            valor_inicial=params.valor_inicial,
            valor_residual=params.valor_residual,
            vida_util_meses=params.vida_util_meses,
            valor_libros=params.valor_libros,
            meses_depreciados=params.meses_depreciados,
        )
    return cuota_saldos_decrecientes(
        valor_inicial=params.valor_inicial,
        valor_residual=params.valor_residual,
        vida_util_meses=params.vida_util_meses,
        valor_libros=params.valor_libros,
    )


def _periodo_calendario(fecha_adquisicion: date, indice_mes: int) -> tuple[int, int]:
    """Año/mes contable del periodo ``indice_mes`` (0 = mes de adquisición)."""
    mes_base = fecha_adquisicion.month - 1 + indice_mes
    anio = fecha_adquisicion.year + mes_base // 12
    mes = mes_base % 12 + 1
    return anio, mes


def proyectar_tabla_depreciacion(
    *,
    valor_inicial: Decimal,
    valor_residual: Decimal,
    vida_util_meses: int,
    metodo: int,
    fecha_adquisicion: date,
    periodos_guardados: dict[tuple[int, int], int] | None = None,
) -> list[dict[str, Any]]:
    """
    Tabla de proyección mes a mes (CA-01): cuota, acumulado y valor en libros.

    ``periodos_guardados``: mapa ``(anio, mes) -> estado`` para marcar filas ya persistidas.
    """
    periodos_guardados = periodos_guardados or {}
    filas: list[dict[str, Any]] = []
    valor_libros = valor_inicial
    acumulado = Decimal("0")

    for indice in range(vida_util_meses):
        if valor_libros <= valor_residual:
            break
        cuota = calcular_cuota_mes(
            ParamsCuotaDepreciacion(
                metodo=metodo,
                valor_inicial=valor_inicial,
                valor_residual=valor_residual,
                vida_util_meses=vida_util_meses,
                valor_libros=valor_libros,
                meses_depreciados=indice,
            )
        )
        if cuota <= 0:
            break
        valor_final = valor_libros - cuota
        if valor_final < valor_residual:
            cuota = valor_libros - valor_residual
            valor_final = valor_residual
        acumulado += cuota
        anio, mes = _periodo_calendario(fecha_adquisicion, indice)
        filas.append(
            {
                "periodo_numero": indice + 1,
                "anio": anio,
                "mes": mes,
                "cuota_depreciacion": str(_redondear(cuota)),
                "depreciacion_acumulada": str(_redondear(acumulado)),
                "valor_libros_final": str(_redondear(valor_final)),
                "estado_periodo": periodos_guardados.get((anio, mes)),
            }
        )
        valor_libros = valor_final
        if valor_libros <= valor_residual:
            break

    return filas
