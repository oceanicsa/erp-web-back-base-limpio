"""Servicios de programas de cupones por visitas."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Optional

from django.utils import timezone

from ewoa.common.models.tercero import Tercero
from ewoa.core.tenant_transaction import atomic_tenant_from_context
from ewoa.marketing.models.base import (
    EstadoCuponChoices,
    EstadoProgresoCuponChoices,
    OrigenVisitaChoices,
)
from ewoa.marketing.models.configuracion import ConfiguracionMarketing
from ewoa.marketing.models.cupon import Cupon
from ewoa.marketing.models.programa_cupon import ProgramaCuponVisita
from ewoa.marketing.models.progreso_cupon import ProgresoCuponVisita
from ewoa.marketing.models.visita import VisitaCliente
from ewoa.marketing.services import cupon_service
from ewoa.marketing.services.campanias import obtener_email_marketing
from ewoa.marketing.services.envio_marketing_service import (
    enviar_correo_programa_visita,
)
from ewoa.marketing.services.evento_campania_service import (
    registrar_cupon_emitido,
    registrar_visita,
)

logger = logging.getLogger(__name__)


@dataclass
class ParticipantePrograma:
    tercero_id: int
    cliente: str
    identificacion: str | None
    visitas_acumuladas: int
    visitas_requeridas: int
    estado: str
    codigo_cupon: str | None = None
    documento_asociado: str | None = None
    ultima_visita: str | None = None


def _obtener_o_crear_progreso(
    programa: ProgramaCuponVisita, tercero_id: int
) -> ProgresoCuponVisita:
    progreso, _creado = ProgresoCuponVisita.objects.get_or_create(
        programa=programa,
        tercero_id=tercero_id,
        defaults={"visitas_acumuladas": 0},
    )
    return progreso


@atomic_tenant_from_context
def registrar_visita_en_programas(
    tercero_id: int,
    *,
    automatico: bool,
    programa_id: Optional[int] = None,
) -> list[ProgresoCuponVisita]:
    """
    Incrementa el progreso en programas activos según modo de registro.
    Si programa_id se indica, solo aplica a ese programa (registro manual).
    """
    return _registrar_visita_en_programas(
        tercero_id, automatico=automatico, programa_id=programa_id
    )


def _registrar_visita_en_programas(
    tercero_id: int,
    *,
    automatico: bool,
    programa_id: Optional[int] = None,
) -> list[ProgresoCuponVisita]:
    programas = ProgramaCuponVisita.objects.filter(activo=True)
    if programa_id:
        programas = programas.filter(pk=programa_id, registro_automatico=False)
    else:
        programas = programas.filter(registro_automatico=automatico)

    actualizados: list[ProgresoCuponVisita] = []
    for programa in programas:
        progreso = _incrementar_progreso(programa, tercero_id)
        if progreso:
            actualizados.append(progreso)
    return actualizados


@atomic_tenant_from_context
def registrar_visita_programa_manual(
    programa_id: int,
    tercero_id: int,
    *,
    usuario=None,
) -> list[ProgresoCuponVisita]:
    """Registra visita manual en un programa: crea VisitaCliente y suma progreso."""
    VisitaCliente.objects.create(
        tercero_id=tercero_id,
        fecha=timezone.localdate(),
        origen=OrigenVisitaChoices.MANUAL,
        usuario=usuario if usuario and getattr(usuario, "pk", None) else None,
    )
    registrar_visita(tercero_id, OrigenVisitaChoices.MANUAL)
    return _registrar_visita_en_programas(
        tercero_id,
        automatico=False,
        programa_id=programa_id,
    )


def _incrementar_progreso(
    programa: ProgramaCuponVisita, tercero_id: int
) -> Optional[ProgresoCuponVisita]:
    progreso = (
        ProgresoCuponVisita.objects.select_for_update()
        .filter(programa=programa, tercero_id=tercero_id)
        .first()
    )
    if not progreso:
        progreso = ProgresoCuponVisita.objects.create(
            programa=programa,
            tercero_id=tercero_id,
            visitas_acumuladas=0,
        )

    if progreso.estado == EstadoProgresoCuponChoices.COMPLETADO:
        if progreso.visitas_acumuladas >= programa.visitas_requeridas:
            return progreso
        progreso.estado = EstadoProgresoCuponChoices.EN_PROGRESO
        progreso.visitas_acumuladas = 0
        progreso.ultimo_cupon = None
        progreso.save(
            update_fields=[
                "estado",
                "visitas_acumuladas",
                "ultimo_cupon",
                "updated_at",
            ]
        )

    progreso.visitas_acumuladas += 1
    progreso.save(update_fields=["visitas_acumuladas", "updated_at"])

    if progreso.visitas_acumuladas >= programa.visitas_requeridas:
        _completar_programa(progreso, programa)

    return progreso


def _completar_programa(
    progreso: ProgresoCuponVisita, programa: ProgramaCuponVisita
) -> None:
    from ewoa.core.middleware import get_current_empresa

    empresa = get_current_empresa()
    empresa_id = getattr(empresa, "id", None)
    empresa_nombre = getattr(empresa, "razon_social", "") or ""

    cupon = cupon_service.emitir_cupon_programa(programa, progreso.tercero_id)
    registrar_cupon_emitido(cupon, regla=None)

    progreso.estado = EstadoProgresoCuponChoices.COMPLETADO
    progreso.ultimo_cupon = cupon
    progreso.save(update_fields=["estado", "ultimo_cupon", "updated_at"])

    if not programa.plantilla_id:
        logger.info(
            "Programa %s completado sin plantilla de correo para tercero %s",
            programa.id,
            progreso.tercero_id,
        )
        return

    tercero = Tercero.objects.filter(pk=progreso.tercero_id).first()
    if not tercero:
        return

    email = obtener_email_marketing(tercero)
    if not email:
        return

    config = ConfiguracionMarketing.obtener()
    enviar_correo_programa_visita(
        programa=programa,
        tercero=tercero,
        email=email,
        cupon=cupon,
        visitas=programa.visitas_requeridas,
        empresa_nombre=empresa_nombre,
        empresa_id=empresa_id,
        configuracion=config,
    )


def listar_participantes(programa: ProgramaCuponVisita) -> list[ParticipantePrograma]:
    progresos = (
        ProgresoCuponVisita.objects.filter(programa=programa)
        .select_related("tercero", "ultimo_cupon")
        .order_by("-visitas_acumuladas", "tercero__descripcion")
    )
    participantes: list[ParticipantePrograma] = []
    for progreso in progresos:
        tercero = progreso.tercero
        cliente = (
            tercero.nombre_persona_o_empresa or tercero.descripcion or ""
        ).strip()
        ultima_visita = (
            VisitaCliente.objects.filter(tercero=tercero)
            .select_related("documento")
            .order_by("-fecha", "-id")
            .first()
        )
        documento_asociado = None
        ultima_visita_fecha = None
        if ultima_visita:
            ultima_visita_fecha = ultima_visita.fecha.isoformat()
            if ultima_visita.documento_id and ultima_visita.documento:
                documento = ultima_visita.documento
                prefijo = getattr(documento, "prefijo", "") or ""
                numero = getattr(documento, "numero_documento", None)
                if prefijo or numero is not None:
                    documento_asociado = f"{prefijo}{numero or ''}".strip()
                else:
                    documento_asociado = str(ultima_visita.documento_id)
        elif progreso.updated_at:
            ultima_visita_fecha = progreso.updated_at.date().isoformat()
        participantes.append(
            ParticipantePrograma(
                tercero_id=progreso.tercero_id,
                cliente=cliente or str(tercero.identificacion or ""),
                identificacion=(tercero.identificacion or "").strip() or None,
                visitas_acumuladas=progreso.visitas_acumuladas,
                visitas_requeridas=programa.visitas_requeridas,
                estado=(
                    "Completado"
                    if progreso.estado == EstadoProgresoCuponChoices.COMPLETADO
                    else "En progreso"
                ),
                codigo_cupon=(
                    progreso.ultimo_cupon.codigo if progreso.ultimo_cupon_id else None
                ),
                documento_asociado=documento_asociado,
                ultima_visita=ultima_visita_fecha,
            )
        )
    return participantes
