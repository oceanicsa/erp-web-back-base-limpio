from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from dateutil.relativedelta import relativedelta
from django.contrib.auth.models import AbstractBaseUser
from django.db import IntegrityError, ProgrammingError
from django.utils import timezone

from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.models.documentos import Documento
from ewoa.users.models import LogroCodigoChoices, OceanicLogro
from ewoa.users.oceanic_common import (
    get_fecha_registro_cuenta,
    is_missing_logro_table,
    schedule_after_commit,
)
from ewoa.users.services.logro_service import LogroSchemaNotReady

logger = logging.getLogger(__name__)

MIN_MOVIMIENTOS_PERSONALIZADOS = 3

PUSH_COPY: dict[str, tuple[str, str]] = {
    LogroCodigoChoices.CUMPLEANOS_3M: (
        "Seguimos caminando juntos 🌊",
        "Tu negocio ya lleva un trimestre construyendo con nosotros.",
    ),
    LogroCodigoChoices.CUMPLEANOS_6M: (
        "Seguimos caminando juntos 🌊",
        "Medio año construyendo tu negocio con Oceanic al lado.",
    ),
    LogroCodigoChoices.CUMPLEANOS_1A: (
        "¡Feliz primer año con Oceanic! 🎂",
        "Hace un año diste el primer paso. Hoy tu negocio ya es otro, y nosotros seguimos aquí.",
    ),
    LogroCodigoChoices.CUMPLEANOS_3A: (
        "3 años de historia juntos 🏆",
        "No todos los negocios llegan hasta aquí. El tuyo sí, y Oceanic ha sido parte de ese camino.",
    ),
}


@dataclass(frozen=True)
class HitoAniversario:
    codigo: str
    delta: relativedelta
    presentacion: str
    boton_primario: str | None = None
    insignia_veterano: bool = False


HITOS_ANIVERSARIO: tuple[HitoAniversario, ...] = (
    HitoAniversario(
        codigo=LogroCodigoChoices.CUMPLEANOS_3M,
        delta=relativedelta(months=3),
        presentacion="simple",
    ),
    HitoAniversario(
        codigo=LogroCodigoChoices.CUMPLEANOS_6M,
        delta=relativedelta(months=6),
        presentacion="simple",
    ),
    HitoAniversario(
        codigo=LogroCodigoChoices.CUMPLEANOS_1A,
        delta=relativedelta(years=1),
        presentacion="fullscreen",
        boton_primario="Ver logros",
    ),
    HitoAniversario(
        codigo=LogroCodigoChoices.CUMPLEANOS_3A,
        delta=relativedelta(years=3),
        presentacion="fullscreen",
        insignia_veterano=True,
    ),
)


def _get_fecha_registro_cuenta(user: AbstractBaseUser):
    return get_fecha_registro_cuenta(user)


def _contar_movimientos_tenant() -> int:
    return Documento.objects.filter(anulado=False).count()


def _build_copy_3m(total_movimientos: int) -> tuple[str, str]:
    titulo = "Seguimos caminando juntos 🌊"
    if total_movimientos < MIN_MOVIMIENTOS_PERSONALIZADOS:
        cuerpo = (
            "Tres meses con Oceanic a tu lado. Seguimos aquí para acompañarte "
            "cuando retomes el ritmo de tu negocio."
        )
    else:
        cuerpo = (
            f"Llevas tres meses usando Oceanic para mover tu negocio. "
            f"Ya tienes {total_movimientos} movimientos registrados — "
            "y esto apenas empieza."
        )
    return titulo, cuerpo


def _build_copy_6m(total_movimientos: int) -> tuple[str, str]:
    titulo = "Seguimos caminando juntos 🌊"
    if total_movimientos < MIN_MOVIMIENTOS_PERSONALIZADOS:
        cuerpo = (
            "Medio año con Oceanic a tu lado. Seguimos aquí para acompañarte "
            "cuando retomes el ritmo de tu negocio."
        )
    else:
        cuerpo = (
            f"Medio año construyendo tu negocio con Oceanic al lado. "
            f"Ya llevas {total_movimientos} movimientos registrados — "
            "y esto sigue creciendo."
        )
    return titulo, cuerpo


def _build_copy_1a(total_movimientos: int) -> tuple[str, str]:
    titulo = "¡Feliz primer año con Oceanic! 🎂"
    if total_movimientos < MIN_MOVIMIENTOS_PERSONALIZADOS:
        cuerpo = (
            "Hace un año diste el primer paso. Seguimos aquí para acompañarte "
            "cuando quieras retomar el impulso de tu negocio."
        )
    else:
        cuerpo = (
            f"Hace un año diste el primer paso. Ya llevas {total_movimientos} "
            "movimientos registrados — hoy tu negocio ya es otro, y nosotros "
            "seguimos aquí para acompañarte al siguiente."
        )
    return titulo, cuerpo


def _build_copy_3a(total_movimientos: int) -> tuple[str, str]:
    titulo = "3 años de historia juntos 🏆"
    if total_movimientos < MIN_MOVIMIENTOS_PERSONALIZADOS:
        cuerpo = (
            "Pocos negocios mantienen el camino con tanta constancia. "
            "Gracias por seguir confiando en nosotros."
        )
    else:
        cuerpo = (
            f"No todos los negocios llegan hasta aquí. El tuyo sí, con "
            f"{total_movimientos} movimientos registrados — y Oceanic ha sido "
            "parte de ese camino. Gracias por seguir confiando en nosotros."
        )
    return titulo, cuerpo


def _build_copy(codigo: str, total_movimientos: int) -> tuple[str, str]:
    if codigo == LogroCodigoChoices.CUMPLEANOS_3M:
        return _build_copy_3m(total_movimientos)
    if codigo == LogroCodigoChoices.CUMPLEANOS_6M:
        return _build_copy_6m(total_movimientos)
    if codigo == LogroCodigoChoices.CUMPLEANOS_1A:
        return _build_copy_1a(total_movimientos)
    if codigo == LogroCodigoChoices.CUMPLEANOS_3A:
        return _build_copy_3a(total_movimientos)
    return "", ""


def _enviar_push_aniversario(user: AbstractBaseUser, codigo: str) -> None:
    copy = PUSH_COPY.get(codigo)
    if not copy:
        return
    titulo, mensaje = copy
    user_id = getattr(user, "pk", None)
    if not user_id:
        return
    try:
        from ewoa.core.services.notification_service import enviar_notificacion_usuario

        enviar_notificacion_usuario(
            user_id,
            titulo,
            mensaje,
            nivel="success",
            evento=codigo,
        )
    except Exception:
        logger.exception("Push aniversario falló user=%s codigo=%s", user_id, codigo)


def _serialize_aniversario_pendiente(
    logro: OceanicLogro, hito: HitoAniversario
) -> dict[str, Any]:
    datos = logro.datos_extra or {}
    total = datos.get("total_movimientos")
    titulo, cuerpo = _build_copy(logro.codigo, int(total or 0))
    return {
        "codigo": logro.codigo,
        "presentacion": hito.presentacion,
        "titulo": titulo,
        "cuerpo": cuerpo,
        "total_movimientos": (
            total if int(total or 0) >= MIN_MOVIMIENTOS_PERSONALIZADOS else None
        ),
        "boton_primario": hito.boton_primario,
        "insignia_veterano": hito.insignia_veterano,
        "baja_actividad": bool(datos.get("baja_actividad")),
    }


def _hito_por_codigo(codigo: str) -> HitoAniversario | None:
    for hito in HITOS_ANIVERSARIO:
        if hito.codigo == codigo:
            return hito
    return None


def get_aniversario_pendiente(user: AbstractBaseUser) -> dict[str, Any] | None:
    for hito in HITOS_ANIVERSARIO:
        try:
            logro = OceanicLogro.objects.get(codigo=hito.codigo)
        except OceanicLogro.DoesNotExist:
            continue

        if logro.modal_visto:
            continue

        return _serialize_aniversario_pendiente(logro, hito)
    return None


@atomic_tenant
def evaluar_y_registrar_aniversarios(user: AbstractBaseUser) -> dict[str, Any] | None:
    """Crea todos los hitos de aniversario vencidos y devuelve el pendiente menor."""
    now = timezone.now()
    fecha_registro = _get_fecha_registro_cuenta(user)
    total_movimientos = _contar_movimientos_tenant()
    baja_actividad = total_movimientos < MIN_MOVIMIENTOS_PERSONALIZADOS

    datos_extra = {
        "total_movimientos": total_movimientos,
        "baja_actividad": baja_actividad,
        "fecha_registro": fecha_registro.isoformat(),
    }

    for hito in HITOS_ANIVERSARIO:
        if OceanicLogro.objects.filter(codigo=hito.codigo).exists():
            continue

        fecha_hito = fecha_registro + hito.delta
        if now < fecha_hito:
            continue

        try:
            OceanicLogro.objects.create(
                codigo=hito.codigo,
                fecha_obtenido=now,
                documento_id=None,
                usuario_disparador=user,
                modal_visto=False,
                datos_extra=datos_extra,
            )
        except IntegrityError:
            continue
        except ProgrammingError as exc:
            if is_missing_logro_table(exc):
                raise LogroSchemaNotReady from exc
            raise

        schedule_after_commit(lambda c=hito.codigo: _enviar_push_aniversario(user, c))

    return get_aniversario_pendiente(user)
