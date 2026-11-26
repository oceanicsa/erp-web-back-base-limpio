"""Resolución de periodos relativos para consultas MCP."""

from __future__ import annotations

from datetime import date, timedelta

from django.utils import timezone

from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp

_PERIODOS_VALIDOS = frozenset(
    {
        "hoy",
        "ayer",
        "esta_semana",
        "este_mes",
        "mes_pasado",
        "ultimos_30_dias",
        "este_trimestre",
        "este_anio",
        "anio_pasado",
    }
)


def _inicio_semana(hoy: date) -> date:
    return hoy - timedelta(days=hoy.weekday())


def _inicio_trimestre(hoy: date) -> date:
    mes_inicio = ((hoy.month - 1) // 3) * 3 + 1
    return date(hoy.year, mes_inicio, 1)


def resolver_rango_fechas(
    *,
    periodo: str | None = None,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
) -> tuple[date, date]:
    if fecha_desde and fecha_hasta:
        if fecha_desde > fecha_hasta:
            raise ErrorMcp(
                CodigoError.PARAMETROS_INVALIDOS,
                "fecha_desde no puede ser posterior a fecha_hasta.",
                datos={
                    "fecha_desde": str(fecha_desde),
                    "fecha_hasta": str(fecha_hasta),
                },
            )
        return fecha_desde, fecha_hasta

    if fecha_desde or fecha_hasta:
        raise ErrorMcp(
            CodigoError.PARAMETROS_INVALIDOS,
            "Indica fecha_desde y fecha_hasta juntas, o usa periodo.",
        )

    clave = (periodo or "ultimos_30_dias").strip().lower()
    if clave not in _PERIODOS_VALIDOS:
        raise ErrorMcp(
            CodigoError.PARAMETROS_INVALIDOS,
            f"Periodo '{periodo}' no reconocido.",
            datos={"periodos_validos": sorted(_PERIODOS_VALIDOS)},
        )

    hoy = timezone.localdate()
    if clave == "hoy":
        return hoy, hoy
    if clave == "ayer":
        ayer = hoy - timedelta(days=1)
        return ayer, ayer
    if clave == "esta_semana":
        return _inicio_semana(hoy), hoy
    if clave == "este_mes":
        return date(hoy.year, hoy.month, 1), hoy
    if clave == "mes_pasado":
        primer_dia_mes = date(hoy.year, hoy.month, 1)
        ultimo_mes = primer_dia_mes - timedelta(days=1)
        return date(ultimo_mes.year, ultimo_mes.month, 1), ultimo_mes
    if clave == "ultimos_30_dias":
        return hoy - timedelta(days=29), hoy
    if clave == "este_trimestre":
        return _inicio_trimestre(hoy), hoy
    if clave == "este_anio":
        return date(hoy.year, 1, 1), hoy
    # anio_pasado
    return date(hoy.year - 1, 1, 1), date(hoy.year - 1, 12, 31)
