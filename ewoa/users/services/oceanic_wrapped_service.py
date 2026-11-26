from __future__ import annotations

import calendar
import logging
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from django.contrib.auth.models import AbstractBaseUser
from django.db import IntegrityError, ProgrammingError
from django.db.models import Count, Sum
from django.utils import timezone

from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento, DocumentoItem, EstadoPagoChoices
from ewoa.users.models import OceanicWrappedEntrega, OceanicWrappedVisto
from ewoa.users.oceanic_common import format_fecha_es, schedule_after_commit

logger = logging.getLogger(__name__)

WRAPPED_TZ = ZoneInfo("America/Bogota")

MESES_ES = (
    "",
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
)

MESES_ES_MINUS = (
    "",
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)

CARD_BACKGROUNDS: dict[str, str] = {
    "intro": "#0B2447",
    "producto": "#0FA3B1",
    "mejor_dia": "#FF6B5B",
    "movimientos": "#E0A100",
    "racha": "#0FA3B1",
    "cierre": "#0B2447",
}

# Dark text required on gold (#E0A100) — white fails WCAG AA
CARD_TEXT_COLORS: dict[str, str] = {
    "intro": "#ffffff",
    "producto": "#ffffff",
    "mejor_dia": "#ffffff",
    "movimientos": "#0B2447",
    "racha": "#ffffff",
    "cierre": "#ffffff",
}


class WrappedSchemaNotReady(Exception):
    """Tablas Oceanic Wrapped aún no migradas en el tenant."""


def _is_missing_schema(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return "oceanic_wrapped" in msg or ("does not exist" in msg and "wrapped" in msg)


def now_local() -> datetime:
    return timezone.now().astimezone(WRAPPED_TZ)


def _now_local() -> datetime:
    return now_local()


def mes_cerrado(now: datetime) -> tuple[int, int]:
    return _mes_cerrado(now)


def _mes_cerrado(now: datetime) -> tuple[int, int]:
    if now.month == 1:
        return now.year - 1, 12
    return now.year, now.month - 1


def _mes_key(year: int, month: int) -> str:
    return f"{year}-{month:02d}"


def _rango_mes(year: int, month: int) -> tuple[date, date]:
    ultimo = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, ultimo)


def _mes_siguiente(year: int, month: int) -> tuple[int, int]:
    if month == 12:
        return year + 1, 1
    return year, month + 1


def _format_fecha_es(fecha: date) -> str:
    return format_fecha_es(fecha, include_year=False)


def _documentos_mes(inicio: date, fin: date):
    return Documento.objects.filter(
        anulado=False,
        fecha__gte=inicio,
        fecha__lte=fin,
    )


def _ventas_mes(inicio: date, fin: date):
    return Documento.objects.filter(
        anulado=False,
        estado_pago=EstadoPagoChoices.PAGADO,
        tipo_de_documento__clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        fecha__gte=inicio,
        fecha__lte=fin,
    )


def _longest_streak(fechas: set[date]) -> int:
    if not fechas:
        return 0
    ordenadas = sorted(fechas)
    mejor = 1
    actual = 1
    for idx in range(1, len(ordenadas)):
        if (ordenadas[idx] - ordenadas[idx - 1]).days == 1:
            actual += 1
            mejor = max(mejor, actual)
        else:
            actual = 1
    return mejor


def _pct_cambio(actual: int, anterior: int) -> tuple[int, str]:
    if anterior <= 0:
        if actual <= 0:
            return 0, "igual"
        return 100, "mas"
    delta = round(((actual - anterior) / anterior) * 100)
    if delta > 0:
        return delta, "mas"
    if delta < 0:
        return abs(delta), "menos"
    return 0, "igual"


def _make_tarjeta(
    card_id: str,
    *,
    titulo: str = "",
    cuerpo: str,
    highlight: str = "",
    show_share: bool = False,
) -> dict[str, Any]:
    return {
        "id": card_id,
        "titulo": titulo,
        "cuerpo": cuerpo,
        "highlight": highlight,
        "bg_color": CARD_BACKGROUNDS[card_id],
        "text_color": CARD_TEXT_COLORS[card_id],
        "show_share": show_share,
    }


def _calcular_stats(year: int, month: int) -> dict[str, Any] | None:
    inicio, fin = _rango_mes(year, month)
    movimientos = _documentos_mes(inicio, fin).count()
    if movimientos <= 0:
        return None

    ventas = _ventas_mes(inicio, fin)
    ventas_count = ventas.count()

    top_producto = (
        DocumentoItem.objects.filter(documento__in=ventas)
        .values("producto__descripcion")
        .annotate(total=Sum("cantidad"))
        .order_by("-total")
        .first()
    )
    producto_nombre: str | None = (top_producto or {}).get(
        "producto__descripcion"
    ) or None

    mejor_dia_row = (
        ventas.values("fecha").annotate(total=Count("id")).order_by("-total").first()
    )
    mejor_dia_fecha = mejor_dia_row["fecha"] if mejor_dia_row else None
    mejor_dia_ventas = int((mejor_dia_row or {}).get("total") or 0)

    if month == 1:
        prev_year, prev_month = year - 1, 12
    else:
        prev_year, prev_month = year, month - 1
    prev_inicio, prev_fin = _rango_mes(prev_year, prev_month)
    movimientos_anterior = _documentos_mes(prev_inicio, prev_fin).count()
    pct_valor, pct_sentido = _pct_cambio(movimientos, movimientos_anterior)

    fechas_venta = set(ventas.values_list("fecha", flat=True))
    racha_dias = _longest_streak(fechas_venta)

    _, next_month = _mes_siguiente(year, month)
    mes_nombre = MESES_ES[month]
    mes_siguiente = MESES_ES[next_month]

    # Copy exacto por tarjeta (placeholders = datos DB)
    if movimientos_anterior <= 0:
        movimientos_copy = f"Registraste {movimientos} movimientos en total este mes."
    elif pct_sentido == "mas":
        movimientos_copy = (
            f"Registraste {movimientos} movimientos en total este mes — "
            f"{pct_valor}% más que el mes anterior."
        )
    elif pct_sentido == "menos":
        movimientos_copy = (
            f"Registraste {movimientos} movimientos en total este mes — "
            f"{pct_valor}% menos que el mes anterior."
        )
    else:
        movimientos_copy = (
            f"Registraste {movimientos} movimientos en total este mes — "
            "igual que el mes anterior."
        )

    tarjetas: list[dict[str, Any]] = [
        _make_tarjeta(
            "intro",
            titulo=f"Así fue tu {mes_nombre} en Oceanic 🌊",
            cuerpo="",
            highlight=mes_nombre,
        ),
    ]

    if producto_nombre:
        tarjetas.append(
            _make_tarjeta(
                "producto",
                cuerpo=(
                    f"Tu producto más vendido fue {producto_nombre}. "
                    "Fue tu protagonista del mes."
                ),
                highlight=producto_nombre,
            )
        )

    if mejor_dia_ventas > 0 and mejor_dia_fecha:
        tarjetas.append(
            _make_tarjeta(
                "mejor_dia",
                cuerpo=(
                    f"Tu mejor día fue el {_format_fecha_es(mejor_dia_fecha)}, "
                    f"con {mejor_dia_ventas} ventas. ¿Qué hiciste distinto ese día?"
                ),
                highlight=str(mejor_dia_ventas),
            )
        )

    tarjetas.append(
        _make_tarjeta(
            "movimientos",
            cuerpo=movimientos_copy,
            highlight=str(movimientos),
        )
    )

    if racha_dias > 0:
        tarjetas.append(
            _make_tarjeta(
                "racha",
                cuerpo=(
                    f"Tu racha más larga fue de {racha_dias} días seguidos vendiendo."
                ),
                highlight=str(racha_dias),
            )
        )

    tarjetas.append(
        _make_tarjeta(
            "cierre",
            cuerpo=(
                "Gracias por construir tu negocio con nosotros este mes. "
                f"Vamos por {mes_siguiente}."
            ),
            highlight=mes_siguiente,
            show_share=True,
        )
    )

    return {
        "mes_key": _mes_key(year, month),
        "mes_nombre": mes_nombre,
        "mes_siguiente_nombre": mes_siguiente,
        "movimientos_mes": movimientos,
        "ventas_mes": ventas_count,
        "tarjetas": tarjetas,
        "share": {
            "mes_nombre": mes_nombre,
            "producto": producto_nombre,
            "mejor_dia_ventas": mejor_dia_ventas if mejor_dia_ventas > 0 else None,
            "movimientos": movimientos,
            "racha_dias": racha_dias if racha_dias > 0 else None,
        },
    }


def _enviar_push_wrapped(
    user: AbstractBaseUser | None,
    mes_nombre: str,
    *,
    empresa_id: int | None = None,
) -> None:
    """Sin user (cron) notifica a la empresa; con user, solo a ese usuario."""
    titulo = f"Tu {mes_nombre} en Oceanic 🌊"
    cuerpo = "Tu resumen mensual ya está listo. Descubre cómo te fue."
    try:
        from ewoa.core.services.notification_service import (
            enviar_notificacion_empresa,
            enviar_notificacion_usuario,
        )

        if user and getattr(user, "pk", None):
            enviar_notificacion_usuario(
                user.pk,
                titulo,
                cuerpo,
                nivel="info",
                evento="oceanic_wrapped",
            )
        elif empresa_id:
            enviar_notificacion_empresa(
                empresa_id,
                titulo,
                cuerpo,
                nivel="info",
                evento="oceanic_wrapped",
            )
    except Exception:
        logger.exception(
            "Push Oceanic Wrapped falló user=%s empresa=%s",
            getattr(user, "pk", None),
            empresa_id,
        )


@atomic_tenant
def _generar_entrega_mes_cerrado(
    *,
    user: AbstractBaseUser | None = None,
    forzar_mes: tuple[int, int] | None = None,
    empresa_id: int | None = None,
) -> OceanicWrappedEntrega | None:
    now = _now_local()
    year, month = forzar_mes or _mes_cerrado(now)
    mes_key = _mes_key(year, month)

    existente = OceanicWrappedEntrega.objects.filter(mes_key=mes_key).first()
    if existente:
        return existente

    stats = _calcular_stats(year, month)
    if not stats:
        return None

    try:
        entrega = OceanicWrappedEntrega.objects.create(
            mes_key=mes_key,
            mes_nombre=stats["mes_nombre"],
            mes_siguiente_nombre=stats["mes_siguiente_nombre"],
            datos=stats,
            entregado_en=timezone.now(),
            movimientos_mes=stats["movimientos_mes"],
        )
    except IntegrityError:
        return OceanicWrappedEntrega.objects.filter(mes_key=mes_key).first()

    mes_nombre = stats["mes_nombre"]
    schedule_after_commit(
        lambda: _enviar_push_wrapped(user, mes_nombre, empresa_id=empresa_id)
    )
    return entrega


def _serialize_wrapped(
    entrega: OceanicWrappedEntrega, user: AbstractBaseUser
) -> dict[str, Any]:
    visto = OceanicWrappedVisto.objects.filter(usuario=user, entrega=entrega).exists()
    datos = entrega.datos or {}
    return {
        "id": entrega.id,
        "mes_key": entrega.mes_key,
        "mes_nombre": entrega.mes_nombre,
        "mes_siguiente_nombre": entrega.mes_siguiente_nombre,
        "tarjetas": datos.get("tarjetas", []),
        "share": datos.get("share", {}),
        "entregado_en": entrega.entregado_en.isoformat(),
        "visto": visto,
        "show_stories": not visto,
    }


def get_estado_oceanic_wrapped(user: AbstractBaseUser) -> dict[str, Any]:
    try:
        now = _now_local()
        year, month = _mes_cerrado(now)
        mes_key = _mes_key(year, month)
        entrega = OceanicWrappedEntrega.objects.filter(mes_key=mes_key).first()
        if entrega is None:
            return {"wrapped_mensual": None}

        return {"wrapped_mensual": _serialize_wrapped(entrega, user)}
    except ProgrammingError as exc:
        if _is_missing_schema(exc):
            raise WrappedSchemaNotReady from exc
        raise


@atomic_tenant
def marcar_visto(user: AbstractBaseUser, entrega_id: int) -> None:
    try:
        entrega = OceanicWrappedEntrega.objects.get(pk=entrega_id)
        OceanicWrappedVisto.objects.get_or_create(usuario=user, entrega=entrega)
    except OceanicWrappedEntrega.DoesNotExist as exc:
        raise ValueError(f"Entrega de Wrapped no encontrada: {entrega_id}") from exc
    except ProgrammingError as exc:
        if _is_missing_schema(exc):
            raise WrappedSchemaNotReady from exc
        raise


def generar_wrapped_cron(
    *,
    forzar_mes: tuple[int, int] | None = None,
    empresa_id: int | None = None,
) -> bool:
    try:
        entrega = _generar_entrega_mes_cerrado(
            user=None, forzar_mes=forzar_mes, empresa_id=empresa_id
        )
        return entrega is not None
    except ProgrammingError as exc:
        if _is_missing_schema(exc):
            raise WrappedSchemaNotReady from exc
        raise
