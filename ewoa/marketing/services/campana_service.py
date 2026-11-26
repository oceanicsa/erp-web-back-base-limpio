"""Campañas fijas del módulo (una por tipo)."""

from __future__ import annotations

from decimal import Decimal

from django.db.models import Count, Max, Q

from ewoa.marketing.models.base import (
    TIPOS_CAMPANA_FIJAS,
    TipoCampaniaChoices,
    TipoDescuentoChoices,
)
from ewoa.marketing.models.envio import EnvioMarketing
from ewoa.marketing.models.plantilla import PlantillaMensajeMarketing
from ewoa.marketing.models.regla import ReglaCampania

NOMBRES_DEFAULT = {
    TipoCampaniaChoices.CUMPLEANOS: "Cumpleaños",
    TipoCampaniaChoices.INACTIVIDAD: "Te extrañamos",
    TipoCampaniaChoices.FECHA_ESPECIAL: "Fecha especial",
}


def _plantilla_inicial(tipo: str) -> PlantillaMensajeMarketing | None:
    return PlantillaMensajeMarketing.objects.filter(activa=True).order_by("id").first()


def obtener_o_crear_campana(tipo: str) -> ReglaCampania | None:
    """Devuelve la campaña del tipo indicado, creando valores base si falta plantilla."""
    existente = (
        ReglaCampania.objects.filter(tipo=tipo)
        .order_by("-activa", "-updated_at")
        .first()
    )
    if existente:
        return existente

    plantilla = _plantilla_inicial(tipo)
    if not plantilla:
        return None

    defaults = {
        "nombre": NOMBRES_DEFAULT.get(tipo, tipo),
        "activa": True,
        "plantilla": plantilla,
        "tipo_descuento": TipoDescuentoChoices.PORCENTAJE,
        "valor_descuento": Decimal("10"),
        "vigencia_cupon_dias": 7,
        "dias_inactividad": 45 if tipo == TipoCampaniaChoices.INACTIVIDAD else None,
        "canal": "EMAIL",
    }
    return ReglaCampania.objects.create(tipo=tipo, **defaults)


def listar_campanas_fijas() -> list[ReglaCampania]:
    """Las tres campañas base; crea fila solo si hay plantilla disponible."""
    campanas: list[ReglaCampania] = []
    for tipo in TIPOS_CAMPANA_FIJAS:
        campana = obtener_o_crear_campana(tipo)
        if campana:
            campanas.append(
                ReglaCampania.objects.select_related("plantilla").get(pk=campana.pk)
            )
    return campanas


def resumen_global_campanas() -> list[dict]:
    """Métricas agregadas de ejecución por tipo de campaña."""
    resumen: list[dict] = []
    for campana in listar_campanas_fijas():
        agregados = EnvioMarketing.objects.filter(regla=campana).aggregate(
            ultima_ejecucion=Max("created_at"),
            terceros_enviados=Count("tercero", distinct=True),
            total_envios=Count("id"),
            envios_exitosos=Count("id", filter=Q(exito=True)),
            envios_fallidos=Count("id", filter=Q(exito=False)),
        )
        resumen.append(
            {
                "tipo": campana.tipo,
                "tipo_display": campana.get_tipo_display(),
                "es_automatica": campana.tipo == TipoCampaniaChoices.CUMPLEANOS,
                "activa": campana.activa,
                "ultima_ejecucion": agregados["ultima_ejecucion"],
                "terceros_enviados": agregados["terceros_enviados"] or 0,
                "total_envios": agregados["total_envios"] or 0,
                "envios_exitosos": agregados["envios_exitosos"] or 0,
                "envios_fallidos": agregados["envios_fallidos"] or 0,
            }
        )
    return resumen
