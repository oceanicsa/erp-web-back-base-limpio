"""
Texto de resolución DIAN en un párrafo (tirilla PDF y ESC/POS).
"""

from __future__ import annotations

from typing import Any


def _fmt_fecha_resolucion(value: Any) -> str:
    if value is None:
        return "-"
    if hasattr(value, "strftime"):
        return value.strftime("%Y/%m/%d")
    raw = str(value).strip()
    if not raw:
        return "-"
    if len(raw) >= 10 and raw[4] == "-":
        return f"{raw[0:4]}/{raw[5:7]}/{raw[8:10]}"
    return raw


def _vigencia_meses(resolucion: dict[str, Any]) -> int | None:
    vigencia = resolucion.get("vigencia")
    if vigencia is not None:
        try:
            meses = int(vigencia)
            return meses if meses > 0 else None
        except (TypeError, ValueError):
            pass
    fecha_desde = resolucion.get("fecha_desde")
    fecha_hasta = resolucion.get("fecha_hasta")
    if (
        fecha_desde
        and fecha_hasta
        and hasattr(fecha_desde, "year")
        and hasattr(fecha_hasta, "year")
    ):
        meses = (fecha_hasta.year - fecha_desde.year) * 12 + (
            fecha_hasta.month - fecha_desde.month
        )
        return meses if meses > 0 else None
    return None


def format_texto_resolucion_dian(
    resolucion: dict[str, Any] | None,
    prefijo: str,
) -> str | None:
    if not resolucion:
        return None
    nro = str(resolucion.get("numero_resolucion") or "").strip()
    if not nro:
        return None

    pfx = (prefijo or str(resolucion.get("prefijo") or "")).strip()
    desde = resolucion.get("desde") or "1"
    hasta = resolucion.get("hasta") or "10000"
    if pfx:
        numeracion = f"{pfx} {desde} al {pfx} {hasta}"
    else:
        numeracion = f"{desde} al {hasta}"

    fd = _fmt_fecha_resolucion(resolucion.get("fecha_desde"))
    fh = _fmt_fecha_resolucion(resolucion.get("fecha_hasta"))
    meses = _vigencia_meses(resolucion)

    texto = (
        f"Resolucion Dian Nro. {nro} con numeracion: {numeracion} "
        f"del {fd} hasta {fh}"
    )
    if meses is not None:
        texto += f" vigencia: {meses} meses"
    return texto
