"""Novedad del mes siguiente cuando el neto no alcanza."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.utils.translation import gettext as _

from ewoa.nomina.models import (
    EstadoNominaChoices,
    NominaConcepto,
    NominaConceptoCalculado,
    NominaNovedad,
)
from ewoa.nomina.services.motor.contexto import ContextoLiquidacion

CODIGO = "DEDUCCION_POR_SUBSANAR"


def _mes_siguiente(fecha: date) -> date:
    if fecha.month == 12:
        return date(fecha.year + 1, 1, 1)
    return date(fecha.year, fecha.month + 1, 1)


def _concepto() -> NominaConcepto | None:
    return NominaConcepto.objects.filter(
        codigo=CODIGO, es_sistema=True, activo=True
    ).first()


def _ya_liquidada(novedad: NominaNovedad, detalle_id: int) -> bool:
    return (
        NominaConceptoCalculado.objects.filter(
            novedad=novedad,
            detalle__estado=EstadoNominaChoices.LIQUIDADA,
        )
        .exclude(detalle_id=detalle_id)
        .exists()
    )


def sincronizar(ctx: ContextoLiquidacion) -> None:
    """Reemplaza la novedad generada por este detalle si todavía no se liquidó."""
    if ctx.detalle.pk is None:
        return
    if ctx.subsanar_previas is None:
        previas = list(NominaNovedad.objects.filter(generada_por_detalle=ctx.detalle))
    else:
        previas = ctx.subsanar_previas
    ya_liquidada = False
    for previa in previas:
        if _ya_liquidada(previa, ctx.detalle.pk):
            ya_liquidada = True
            continue
        previa.delete()
    if ya_liquidada:
        return
    monto = Decimal(ctx.bases.get("subsanar_monto") or "0")
    if monto <= 0:
        return
    concepto = _concepto()
    if concepto is None:
        return
    inicio = _mes_siguiente(ctx.fecha_fin)
    origen = ctx.bases.get("subsanar_origen")
    NominaNovedad.objects.create(
        empleado=ctx.empleado,
        concepto=concepto,
        fecha_inicio=inicio,
        fecha_fin=inicio,
        valor=monto,
        valor_resuelto=monto,
        generada_por_detalle=ctx.detalle,
        origen_novedad_id=origen or None,
        observacion=_("Deducción por subsanar"),
    )
