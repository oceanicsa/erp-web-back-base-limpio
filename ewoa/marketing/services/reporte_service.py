"""Resumen operativo ampliado del módulo Servicio al Cliente."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional

from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from ewoa.marketing.models.base import EstadoCuponChoices, TipoDescuentoChoices
from ewoa.marketing.models.cupon import Cupon
from ewoa.marketing.models.envio import EnvioMarketing


def _inicio_mes(ref: Optional[date] = None) -> date:
    hoy = ref or timezone.localdate()
    return hoy.replace(day=1)


def resumen_marketing(hoy: Optional[date] = None) -> dict:
    hoy = hoy or timezone.localdate()
    inicio = _inicio_mes(hoy)

    envios_qs = EnvioMarketing.objects.filter(created_at__date__gte=inicio)
    envios = envios_qs.aggregate(
        total=Count("id"),
        exitosos=Count("id", filter=Q(exito=True)),
        fallidos=Count("id", filter=Q(exito=False)),
        entregados=Count("id", filter=Q(entregado_en__isnull=False)),
        aperturas=Count("id", filter=Q(abierto_veces__gt=0)),
        clics=Count("id", filter=Q(clic_veces__gt=0)),
        excedentes=Count("id", filter=Q(es_excedente=True, exito=True)),
    )
    cupones = Cupon.objects.filter(created_at__date__gte=inicio).aggregate(
        emitidos=Count("id"),
        redimidos=Count("id", filter=Q(estado=EstadoCuponChoices.REDIMIDO)),
        vencidos=Count("id", filter=Q(estado=EstadoCuponChoices.VENCIDO)),
        anulados=Count("id", filter=Q(estado=EstadoCuponChoices.ANULADO)),
        vigentes=Count("id", filter=Q(estado=EstadoCuponChoices.EMITIDO)),
        descuento_redimido_valor_fijo=Coalesce(
            Sum(
                "valor_descuento",
                filter=Q(
                    estado=EstadoCuponChoices.REDIMIDO,
                    tipo_descuento=TipoDescuentoChoices.VALOR,
                ),
            ),
            Decimal("0"),
        ),
        descuento_redimido_porcentaje_puntos=Coalesce(
            Sum(
                "valor_descuento",
                filter=Q(
                    estado=EstadoCuponChoices.REDIMIDO,
                    tipo_descuento=TipoDescuentoChoices.PORCENTAJE,
                ),
            ),
            Decimal("0"),
        ),
    )

    exitosos = envios["exitosos"] or 0
    entregados = envios["entregados"] or 0
    aperturas = envios["aperturas"] or 0
    clics = envios["clics"] or 0
    emitidos = cupones["emitidos"] or 0
    redimidos = cupones["redimidos"] or 0

    tasa_redencion = round((redimidos / emitidos) * 100, 2) if emitidos else 0.0
    tasa_entrega = round((entregados / exitosos) * 100, 2) if exitosos else 0.0
    tasa_apertura = round((aperturas / exitosos) * 100, 2) if exitosos else 0.0
    tasa_clic = round((clics / exitosos) * 100, 2) if exitosos else 0.0
    tasa_conversion = round((redimidos / exitosos) * 100, 2) if exitosos else 0.0
    roi_estimado = float(cupones["descuento_redimido_valor_fijo"] or 0)
    descuento_porcentaje_puntos = float(
        cupones["descuento_redimido_porcentaje_puntos"] or 0
    )

    return {
        "periodo_inicio": inicio.isoformat(),
        "periodo_fin": hoy.isoformat(),
        "envios_total": envios["total"] or 0,
        "envios_exitosos": exitosos,
        "envios_fallidos": envios["fallidos"] or 0,
        "envios_entregados": entregados,
        "envios_con_apertura": aperturas,
        "envios_con_clic": clics,
        "envios_excedentes": envios["excedentes"] or 0,
        "cupones_emitidos": emitidos,
        "cupones_redimidos": redimidos,
        "cupones_vencidos": cupones["vencidos"] or 0,
        "cupones_anulados": cupones["anulados"] or 0,
        "cupones_vigentes": cupones["vigentes"] or 0,
        "tasa_redencion": tasa_redencion,
        "tasa_entrega": tasa_entrega,
        "tasa_apertura": tasa_apertura,
        "tasa_clic": tasa_clic,
        "tasa_conversion": tasa_conversion,
        "roi_estimado_descuento": roi_estimado,
        "descuento_redimido_valor_fijo": roi_estimado,
        "descuento_redimido_porcentaje_puntos": descuento_porcentaje_puntos,
        "canales_disponibles": ["EMAIL"],
        "canales_fase_2": ["SMS"],
    }
