from __future__ import annotations

import logging
import random
from datetime import datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from django.contrib.auth.models import AbstractBaseUser
from django.db import IntegrityError, ProgrammingError
from django.utils import timezone

from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.users.constants.proposito_contenido import (
    PREGUNTA_CAMPO_LABEL,
    PREGUNTA_TITULO,
    PREGUNTAS_REFLEXIVAS,
    TIP_CIERRE,
    TIP_TITULO,
    TIPS_SEMANALES,
    TODOS_PREGUNTA_IDS,
    TODOS_TIP_IDS,
)
from ewoa.users.models import (
    OceanicPreguntaRespuestaPrivada,
    OceanicPropositoEntrega,
    OceanicPropositoVisto,
)
from ewoa.users.oceanic_common import schedule_after_commit

logger = logging.getLogger(__name__)

PROPOSITO_TZ = ZoneInfo("America/Bogota")
TIP_HORA = time(9, 0)
PREGUNTA_HORA = time(7, 30)
TIPS_GUARDADOS_LIMIT = 52


class PropositoSchemaNotReady(Exception):
    """Tablas proposito semanal aún no migradas en el tenant."""


def _is_missing_schema(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return "oceanic_proposito" in msg or (
        "does not exist" in msg and "proposito" in msg
    )


def now_local() -> datetime:
    return timezone.now().astimezone(PROPOSITO_TZ)


def _now_local() -> datetime:
    return now_local()


def _semana_key(dt: datetime) -> str:
    iso = dt.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def _paso_hora_programada(now: datetime, programada: time) -> bool:
    return (now.hour, now.minute) >= (programada.hour, programada.minute)


def _siguiente_contenido_id(tipo: str) -> int:
    """Elige tip/pregunta al azar del catálogo completo (puede repetirse)."""
    if tipo == OceanicPropositoEntrega.Tipo.TIP:
        catalogo = TODOS_TIP_IDS
    else:
        catalogo = TODOS_PREGUNTA_IDS
    return random.choice(catalogo)


def _texto_contenido(tipo: str, contenido_id: int) -> str:
    if tipo == OceanicPropositoEntrega.Tipo.TIP:
        return TIPS_SEMANALES[contenido_id]
    return PREGUNTAS_REFLEXIVAS[contenido_id]


def _enviar_push_entrega(
    user: AbstractBaseUser | None,
    *,
    titulo: str,
    cuerpo: str,
    evento: str,
    empresa_id: int | None,
) -> None:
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
                evento=evento,
            )
        elif empresa_id:
            enviar_notificacion_empresa(
                empresa_id,
                titulo,
                cuerpo,
                nivel="info",
                evento=evento,
            )
    except Exception:
        logger.exception("Push proposito semanal falló evento=%s", evento)


@atomic_tenant
def _crear_entrega_si_aplica(
    tipo: str,
    *,
    forzar: bool = False,
    user: AbstractBaseUser | None = None,
    empresa_id: int | None = None,
) -> OceanicPropositoEntrega | None:
    now = _now_local()
    semana = _semana_key(now)

    if tipo == OceanicPropositoEntrega.Tipo.TIP:
        if now.weekday() != 4 and not forzar:
            return None
        if not forzar and not _paso_hora_programada(now, TIP_HORA):
            return None
    else:
        if now.weekday() != 0 and not forzar:
            return None
        if not forzar and not _paso_hora_programada(now, PREGUNTA_HORA):
            return None

    existente = OceanicPropositoEntrega.objects.filter(
        tipo=tipo, semana_key=semana
    ).first()
    if existente:
        return existente

    contenido_id = _siguiente_contenido_id(tipo)
    texto = _texto_contenido(tipo, contenido_id)

    try:
        entrega = OceanicPropositoEntrega.objects.create(
            tipo=tipo,
            contenido_id=contenido_id,
            semana_key=semana,
            texto=texto,
            entregado_en=timezone.now(),
            push_enviado=False,
        )
    except IntegrityError:
        return OceanicPropositoEntrega.objects.filter(
            tipo=tipo, semana_key=semana
        ).first()

    if tipo == OceanicPropositoEntrega.Tipo.TIP:
        titulo = TIP_TITULO
        cuerpo = texto
        evento = "tip_semanal"
    else:
        titulo = PREGUNTA_TITULO
        cuerpo = texto
        evento = "pregunta_reflexiva"

    entrega_id = entrega.id
    schedule_after_commit(
        lambda: _completar_push_entrega(
            entrega_id,
            user=user,
            titulo=titulo,
            cuerpo=cuerpo,
            evento=evento,
            empresa_id=empresa_id,
        )
    )
    return entrega


def _completar_push_entrega(
    entrega_id: int,
    *,
    user: AbstractBaseUser | None,
    titulo: str,
    cuerpo: str,
    evento: str,
    empresa_id: int | None,
) -> None:
    _enviar_push_entrega(
        user,
        titulo=titulo,
        cuerpo=cuerpo,
        evento=evento,
        empresa_id=empresa_id,
    )
    OceanicPropositoEntrega.objects.filter(pk=entrega_id).update(push_enviado=True)


def _serialize_tip(
    entrega: OceanicPropositoEntrega, user: AbstractBaseUser
) -> dict[str, Any]:
    visto = OceanicPropositoVisto.objects.filter(usuario=user, entrega=entrega).exists()
    return {
        "id": entrega.id,
        "contenido_id": entrega.contenido_id,
        "titulo": TIP_TITULO,
        "texto": entrega.texto,
        "cierre": TIP_CIERRE,
        "semana_key": entrega.semana_key,
        "entregado_en": entrega.entregado_en.isoformat(),
        "visto": visto,
        "show_card": not visto,
    }


def _serialize_pregunta(
    entrega: OceanicPropositoEntrega, user: AbstractBaseUser
) -> dict[str, Any]:
    visto = OceanicPropositoVisto.objects.filter(usuario=user, entrega=entrega).exists()
    respuesta_obj = OceanicPreguntaRespuestaPrivada.objects.filter(
        usuario=user, entrega=entrega
    ).first()
    return {
        "id": entrega.id,
        "contenido_id": entrega.contenido_id,
        "titulo": PREGUNTA_TITULO,
        "texto": entrega.texto,
        "campo_label": PREGUNTA_CAMPO_LABEL,
        "semana_key": entrega.semana_key,
        "entregado_en": entrega.entregado_en.isoformat(),
        "respuesta": respuesta_obj.respuesta if respuesta_obj else "",
        "visto": visto,
        "show_card": not visto,
    }


def _tips_guardados() -> list[dict[str, Any]]:
    entregas = OceanicPropositoEntrega.objects.filter(
        tipo=OceanicPropositoEntrega.Tipo.TIP
    ).order_by("-entregado_en")[:TIPS_GUARDADOS_LIMIT]
    return [
        {
            "id": entrega.id,
            "contenido_id": entrega.contenido_id,
            "titulo": TIP_TITULO,
            "texto": entrega.texto,
            "cierre": TIP_CIERRE,
            "semana_key": entrega.semana_key,
            "entregado_en": entrega.entregado_en.isoformat(),
        }
        for entrega in entregas
    ]


def _respuestas_guardadas(user: AbstractBaseUser) -> list[dict[str, Any]]:
    rows = (
        OceanicPreguntaRespuestaPrivada.objects.filter(usuario=user)
        .select_related("entrega")
        .order_by("-updated_at")
    )
    result: list[dict[str, Any]] = []
    for row in rows:
        respuesta = (row.respuesta or "").strip()
        if not respuesta:
            continue
        entrega = row.entrega
        if entrega.tipo != OceanicPropositoEntrega.Tipo.PREGUNTA:
            continue
        result.append(
            {
                "id": entrega.id,
                "contenido_id": entrega.contenido_id,
                "titulo": PREGUNTA_TITULO,
                "pregunta": entrega.texto,
                "respuesta": respuesta,
                "semana_key": entrega.semana_key,
                "entregado_en": entrega.entregado_en.isoformat(),
                "actualizado_en": row.updated_at.isoformat(),
            }
        )
    return result


def _run_or_schema_not_ready(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ProgrammingError as exc:
        if _is_missing_schema(exc):
            raise PropositoSchemaNotReady from exc
        raise


def get_estado_proposito_semanal(user: AbstractBaseUser) -> dict[str, Any]:
    def _inner() -> dict[str, Any]:
        now = _now_local()
        semana = _semana_key(now)

        tip = OceanicPropositoEntrega.objects.filter(
            tipo=OceanicPropositoEntrega.Tipo.TIP, semana_key=semana
        ).first()
        pregunta = OceanicPropositoEntrega.objects.filter(
            tipo=OceanicPropositoEntrega.Tipo.PREGUNTA, semana_key=semana
        ).first()

        return {
            "tip_semanal": _serialize_tip(tip, user) if tip else None,
            "pregunta_reflexiva": (
                _serialize_pregunta(pregunta, user) if pregunta else None
            ),
            "tips_guardados": _tips_guardados(),
            "respuestas_guardadas": _respuestas_guardadas(user),
        }

    return _run_or_schema_not_ready(_inner)


@atomic_tenant
def marcar_visto(user: AbstractBaseUser, entrega_id: int) -> None:
    try:
        entrega = OceanicPropositoEntrega.objects.get(pk=entrega_id)
        OceanicPropositoVisto.objects.get_or_create(usuario=user, entrega=entrega)
    except OceanicPropositoEntrega.DoesNotExist as exc:
        raise ValueError(f"Entrega no encontrada: {entrega_id}") from exc
    except ProgrammingError as exc:
        if _is_missing_schema(exc):
            raise PropositoSchemaNotReady from exc
        raise


@atomic_tenant
def guardar_respuesta_reflexiva(
    user: AbstractBaseUser, entrega_id: int, respuesta: str
) -> None:
    texto = respuesta or ""
    try:
        entrega = OceanicPropositoEntrega.objects.get(
            pk=entrega_id, tipo=OceanicPropositoEntrega.Tipo.PREGUNTA
        )
        obj, _ = OceanicPreguntaRespuestaPrivada.objects.get_or_create(
            usuario=user,
            entrega=entrega,
            defaults={"respuesta": texto},
        )
        if obj.respuesta != texto:
            obj.respuesta = texto
            obj.save(update_fields=["respuesta", "updated_at"])
    except OceanicPropositoEntrega.DoesNotExist as exc:
        raise ValueError(
            f"La entrega {entrega_id} no existe o no es una pregunta reflexiva"
        ) from exc
    except ProgrammingError as exc:
        if _is_missing_schema(exc):
            raise PropositoSchemaNotReady from exc
        raise


def entregar_proposito_cron(
    *,
    tipo: str,
    empresa_id: int,
    forzar: bool = True,
) -> bool:
    """Invocado por cron multi-tenant; `forzar` omite checks día/hora."""
    try:
        entrega = _crear_entrega_si_aplica(
            tipo,
            forzar=forzar,
            user=None,
            empresa_id=empresa_id,
        )
        return entrega is not None
    except ProgrammingError as exc:
        if _is_missing_schema(exc):
            raise PropositoSchemaNotReady from exc
        raise
