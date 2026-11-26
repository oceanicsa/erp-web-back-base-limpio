from __future__ import annotations

import logging
from typing import Any

from django.contrib.auth.models import AbstractBaseUser
from django.db import IntegrityError, ProgrammingError
from django.utils import timezone

from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento, EstadoPagoChoices
from ewoa.users.constants.logro_oceanic_constants import (
    LOGRO_DESCRIPCIONES,
    PUSH_RACHA_MENSAJE_TPL,
    PUSH_RACHA_TITULO_TPL,
    primera_venta_modal_copy,
)
from ewoa.users.models import LogroCodigoChoices, OceanicLogro, OceanicRachaVentas
from ewoa.users.oceanic_common import is_missing_logro_table, schedule_after_commit

logger = logging.getLogger(__name__)

RACHA_VENTAS_META_INICIAL = 10
RACHA_VENTAS_GAP_DIAS = 15


def _meta_para_contador(contador: int) -> int:
    """Siguiente hito: 10 → 100 → 1000 … según ventas acumuladas en la racha."""
    if contador < RACHA_VENTAS_META_INICIAL:
        return RACHA_VENTAS_META_INICIAL
    meta = RACHA_VENTAS_META_INICIAL
    while meta <= contador:
        meta *= 10
    return meta


def _es_hito_racha(contador: int) -> bool:
    if contador < RACHA_VENTAS_META_INICIAL:
        return False
    temp = contador
    while temp % 10 == 0:
        temp //= 10
    return temp == 1


class LogroSchemaNotReady(Exception):
    """Tabla oceanic_logro aún no migrada en el tenant."""


def _is_missing_logro_table(exc: BaseException) -> bool:
    return is_missing_logro_table(exc)


def _serialize_racha_state(
    racha: OceanicRachaVentas | None,
    *,
    insignia_desbloqueada: bool,
    completada_reciente: bool = False,
) -> dict[str, Any]:
    contador = racha.contador_actual if racha else 0
    meta = _meta_para_contador(contador)
    faltan = max(meta - contador, 0)
    return {
        "contador_actual": contador,
        "meta": meta,
        "faltan": faltan,
        "insignia_desbloqueada": insignia_desbloqueada,
        "completada_reciente": completada_reciente,
        "rachas_completadas": racha.rachas_completadas if racha else 0,
    }


def _insignia_constante_desbloqueada() -> bool:
    return OceanicLogro.objects.filter(
        codigo=LogroCodigoChoices.RACHA_10_VENTAS
    ).exists()


def _enviar_push_racha_completada(user: AbstractBaseUser, *, hito: int) -> None:
    user_id = getattr(user, "pk", None)
    if not user_id:
        return
    titulo = PUSH_RACHA_TITULO_TPL.format(hito=hito)
    mensaje = PUSH_RACHA_MENSAJE_TPL.format(hito=hito)
    try:
        from ewoa.core.services.notification_service import enviar_notificacion_usuario

        enviar_notificacion_usuario(
            user_id,
            titulo,
            mensaje,
            nivel="success",
            evento="racha_10_ventas",
        )
    except Exception:
        logger.exception(
            "No se pudo enviar push de racha %s ventas user=%s", hito, user_id
        )


def _serialize_logro(logro: OceanicLogro, *, user: AbstractBaseUser) -> dict[str, Any]:
    show_modal = (
        not logro.modal_visto
        and logro.usuario_disparador_id is not None
        and logro.usuario_disparador_id == getattr(user, "pk", None)
    )
    return {
        "codigo": logro.codigo,
        "titulo": logro.get_codigo_display(),
        "descripcion": LOGRO_DESCRIPCIONES.get(logro.codigo, ""),
        "fecha_obtenido": logro.fecha_obtenido.isoformat(),
        "documento_id": logro.documento_id,
        "modal_visto": logro.modal_visto,
        "show_modal": show_modal,
        "datos_extra": logro.datos_extra or {},
    }


def serialize_logros_for_user(
    user: AbstractBaseUser, logros: list[OceanicLogro]
) -> dict[str, Any]:
    serialized = [_serialize_logro(logro, user=user) for logro in logros]
    pending = next(
        (item["codigo"] for item in serialized if item.get("show_modal")),
        None,
    )
    return {
        "logros": serialized,
        "pending_celebration": pending,
        "primera_venta_modal": (
            primera_venta_modal_copy()
            if pending == LogroCodigoChoices.PRIMERA_VENTA
            else None
        ),
        "racha_ventas": _serialize_racha_state(
            OceanicRachaVentas.objects.first(),
            insignia_desbloqueada=_insignia_constante_desbloqueada(),
        ),
    }


def list_logros(user: AbstractBaseUser) -> dict[str, Any]:
    try:
        from ewoa.users.services.aniversario_service import get_aniversario_pendiente

        logros = list(OceanicLogro.objects.all().order_by("fecha_obtenido"))
        payload = serialize_logros_for_user(user, logros)
        payload["aniversario_pendiente"] = get_aniversario_pendiente(user)
        return payload
    except ProgrammingError as exc:
        if _is_missing_logro_table(exc):
            raise LogroSchemaNotReady from exc
        raise


@atomic_tenant
def registrar_primera_venta_si_aplica(
    user: AbstractBaseUser, documento: Documento
) -> dict[str, Any] | None:
    """Registra logro de primera venta si este pago cierra la primera FV del tenant."""
    try:
        clase = documento.tipo_de_documento.clase_documento
    except AttributeError:
        return None

    if clase != TipoDocumentoConstants.CLASE_FACTURA_VENTA:
        return None

    if OceanicLogro.objects.filter(codigo=LogroCodigoChoices.PRIMERA_VENTA).exists():
        return None

    count = Documento.objects.filter(
        estado_pago=EstadoPagoChoices.PAGADO,
        anulado=False,
        tipo_de_documento__clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    ).count()
    if count != 1:
        return None

    try:
        logro = OceanicLogro.objects.create(
            codigo=LogroCodigoChoices.PRIMERA_VENTA,
            fecha_obtenido=timezone.now(),
            documento_id=documento.id,
            usuario_disparador=user,
            modal_visto=False,
        )
    except IntegrityError:
        return None
    except ProgrammingError as exc:
        if _is_missing_logro_table(exc):
            logger.info(
                "Logro primera venta diferido: tabla oceanic_logro ausente user=%s",
                getattr(user, "pk", None),
            )
            raise LogroSchemaNotReady from exc
        raise

    milestone = _serialize_logro(logro, user=user)
    modal_copy = primera_venta_modal_copy()
    return {
        "code": logro.codigo,
        "first_sale": True,
        "fecha": logro.fecha_obtenido.isoformat(),
        "show_modal": milestone["show_modal"],
        **modal_copy,
    }


@atomic_tenant
def marcar_modal_visto(user: AbstractBaseUser, codigo: str) -> OceanicLogro:
    try:
        logro = OceanicLogro.objects.get(codigo=codigo)
    except OceanicLogro.DoesNotExist as exc:
        raise ValueError(f"Logro no encontrado: {codigo}") from exc
    except ProgrammingError as exc:
        if _is_missing_logro_table(exc):
            raise LogroSchemaNotReady from exc
        raise

    if codigo not in {
        LogroCodigoChoices.CUMPLEANOS_3M,
        LogroCodigoChoices.CUMPLEANOS_6M,
        LogroCodigoChoices.CUMPLEANOS_1A,
        LogroCodigoChoices.CUMPLEANOS_3A,
    }:
        if (
            logro.usuario_disparador_id is not None
            and logro.usuario_disparador_id != getattr(user, "pk", None)
        ):
            raise ValueError(
                "Solo quien registró la primera venta puede cerrar el modal."
            )

    if not logro.modal_visto:
        logro.modal_visto = True
        logro.save(update_fields=["modal_visto"])

    return logro


@atomic_tenant
def actualizar_racha_ventas_si_aplica(
    user: AbstractBaseUser, documento: Documento
) -> dict[str, Any] | None:
    """Incrementa racha tras FV pagada; resetea si pasaron >15 días sin venta."""
    try:
        clase = documento.tipo_de_documento.clase_documento
    except AttributeError:
        return None

    if clase != TipoDocumentoConstants.CLASE_FACTURA_VENTA:
        return None

    now = timezone.now()
    try:
        racha = OceanicRachaVentas.objects.select_for_update().filter(pk=1).first()
        if racha is None:
            try:
                racha = OceanicRachaVentas.objects.create(pk=1, contador_actual=0)
            except IntegrityError:
                racha = OceanicRachaVentas.objects.select_for_update().get(pk=1)
    except ProgrammingError as exc:
        if _is_missing_logro_table(exc):
            logger.info(
                "Racha de ventas diferida: tabla oceanic_racha_ventas ausente user=%s",
                getattr(user, "pk", None),
            )
            raise LogroSchemaNotReady from exc
        raise

    if racha.ultima_venta_en:
        dias_sin_venta = (now.date() - racha.ultima_venta_en.date()).days
        if dias_sin_venta > RACHA_VENTAS_GAP_DIAS:
            racha.contador_actual = 0

    racha.contador_actual += 1
    racha.ultima_venta_en = now
    completada = _es_hito_racha(racha.contador_actual)

    if completada:
        racha.rachas_completadas += 1

        if (
            racha.contador_actual == RACHA_VENTAS_META_INICIAL
            and not _insignia_constante_desbloqueada()
        ):
            try:
                OceanicLogro.objects.create(
                    codigo=LogroCodigoChoices.RACHA_10_VENTAS,
                    fecha_obtenido=now,
                    documento_id=documento.id,
                    usuario_disparador=user,
                    modal_visto=True,
                )
            except IntegrityError:
                pass

        schedule_after_commit(
            lambda h=racha.contador_actual: _enviar_push_racha_completada(user, hito=h)
        )

    racha.save(
        update_fields=[
            "contador_actual",
            "ultima_venta_en",
            "rachas_completadas",
            "updated_at",
        ]
    )

    return _serialize_racha_state(
        racha,
        insignia_desbloqueada=_insignia_constante_desbloqueada(),
        completada_reciente=completada,
    )


@atomic_tenant
def procesar_logros_tras_venta_pagada(
    user: AbstractBaseUser, documento: Documento
) -> dict[str, Any]:
    """Orquesta logros de propósito tras pagar una factura de venta.

    Cada hito se aísla: un schema pendiente en uno no puede tumbar el otro ni el pago.
    """
    payload: dict[str, Any] = {}

    try:
        milestone = registrar_primera_venta_si_aplica(user, documento)
    except LogroSchemaNotReady:
        milestone = None
    if milestone:
        payload["milestone"] = milestone

    try:
        racha = actualizar_racha_ventas_si_aplica(user, documento)
    except LogroSchemaNotReady:
        racha = None
    if racha:
        payload["racha_ventas"] = racha

    try:
        from ewoa.users.services.diploma_primer_mes_service import (
            intentar_upgrade_diploma_reactivacion,
        )

        intentar_upgrade_diploma_reactivacion(user)
    except Exception:
        logger.exception(
            "Upgrade diploma reactivación falló user=%s", getattr(user, "pk", None)
        )

    return payload
