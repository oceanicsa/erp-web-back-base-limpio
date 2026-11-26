"""Orquestador de la ejecución diaria de campañas para una empresa."""

from __future__ import annotations

import logging
from datetime import date
from typing import Iterable, List, Optional

from django.utils import timezone

from ewoa.marketing.models.base import (
    TIPOS_CAMPANA_AUTOMATICAS,
    TIPOS_CAMPANA_MANUALES,
    TipoCampaniaChoices,
)
from ewoa.marketing.models.configuracion import ConfiguracionMarketing
from ewoa.marketing.models.regla import ReglaCampania
from ewoa.marketing.services import cupon_service
from ewoa.marketing.services.campanias import ResumenCampania, ejecutar_regla
from ewoa.marketing.services.marketing_cupo_service import obtener_cupo_marketing

logger = logging.getLogger(__name__)


def ejecutar_campanias(
    empresa_id: int,
    empresa_nombre: str = "",
    using_db: Optional[str] = None,
    hoy: Optional[date] = None,
    solo_regla_id: Optional[int] = None,
    solo_tipos: Optional[Iterable[str]] = None,
    excluir_tipos: Optional[Iterable[str]] = None,
) -> dict:
    """
    Ejecuta las campañas del día para una empresa.

    Returns:
        Resumen con el estado del cupo y el detalle por regla.
    """
    hoy = hoy or timezone.localdate()
    config = ConfiguracionMarketing.obtener()
    cupo = obtener_cupo_marketing(empresa_id, using_db=using_db)

    resumen_base = {
        "empresa_id": empresa_id,
        "fecha": hoy.isoformat(),
        "cupo": {
            "activo": cupo.activo,
            "limite": cupo.limite,
            "consumo": cupo.consumo,
            "consumo_dia": cupo.consumo_dia,
            "tope_diario": cupo.tope_diario,
            "disponibles": cupo.disponibles,
            "puede_enviar": cupo.puede_enviar,
            "permitir_excedente": cupo.permitir_excedente,
            "excedentes_mes": cupo.excedentes_mes,
            "fuente": cupo.consumo_fuente,
        },
        "reglas": [],
        "cupones_vencidos": 0,
    }

    resumen_base["cupones_vencidos"] = cupon_service.vencer_cupones_expirados()

    if not cupo.activo:
        resumen_base["detalle"] = "El módulo no está activo para la empresa."
        return resumen_base
    if not cupo.puede_enviar:
        resumen_base["detalle"] = "Sin cupo disponible para enviar campañas."
        return resumen_base

    reglas = ReglaCampania.objects.filter(activa=True).select_related("plantilla")
    if solo_regla_id:
        reglas = reglas.filter(pk=solo_regla_id)
    if solo_tipos:
        reglas = reglas.filter(tipo__in=list(solo_tipos))
    if excluir_tipos:
        reglas = reglas.exclude(tipo__in=list(excluir_tipos))

    resultados: List[ResumenCampania] = []
    for regla in reglas:
        if regla.tipo == TipoCampaniaChoices.VISITAS:
            resultados.append(
                ResumenCampania(
                    regla_id=regla.id,
                    regla_nombre=regla.nombre,
                    tipo=regla.tipo,
                    motivos=[
                        "tipo de campaña obsoleto; use programas de cupones por visitas"
                    ],
                )
            )
            continue

        if not regla.plantilla_id:
            resultados.append(
                ResumenCampania(
                    regla_id=regla.id,
                    regla_nombre=regla.nombre,
                    tipo=regla.tipo,
                    motivos=["sin plantilla configurada"],
                )
            )
            continue

        if not regla.plantilla.activa:
            resultados.append(
                ResumenCampania(
                    regla_id=regla.id,
                    regla_nombre=regla.nombre,
                    tipo=regla.tipo,
                    motivos=["la plantilla está inactiva"],
                )
            )
            continue

        resultado = ejecutar_regla(
            regla=regla,
            cupo=cupo,
            empresa_nombre=empresa_nombre,
            empresa_id=empresa_id,
            config=config,
            hoy=hoy,
        )
        cupo.consumo += resultado.enviados
        cupo.consumo_dia += resultado.enviados
        resultados.append(resultado)

    resumen_base["reglas"] = [r.como_dict() for r in resultados]
    resumen_base["total_enviados"] = sum(r.enviados for r in resultados)
    return resumen_base


def ejecutar_campanas_automaticas(**kwargs) -> dict:
    """Solo campañas automáticas (Cumpleaños)."""
    return ejecutar_campanias(solo_tipos=TIPOS_CAMPANA_AUTOMATICAS, **kwargs)


def ejecutar_campanas_manuales(**kwargs) -> dict:
    """Solo campañas manuales (Te extrañamos, Fecha especial)."""
    return ejecutar_campanias(solo_tipos=TIPOS_CAMPANA_MANUALES, **kwargs)
