"""Persistencia de la conversación. El estado de negocio sigue en el ERP."""

from __future__ import annotations

from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import F

from ewoa.core.models.parametrizacion_agente import (
    EstadoParametrizacionAgente,
    ParametrizacionAgenteMensaje,
    ParametrizacionAgenteSesion,
    RolParametrizacionAgente,
)
from ewoa.core.services.parametrizacion_agente.estado import (
    leer_slots,
    slots_vacios,
)
from ewoa.core.tenant_transaction import resolve_tenant_db_alias


class ParametrizacionAgenteRepo:
    @staticmethod
    def obtener_en_curso(user) -> ParametrizacionAgenteSesion | None:
        return (
            ParametrizacionAgenteSesion.objects.filter(
                usuario=user,
                estado=EstadoParametrizacionAgente.EN_CURSO,
            )
            .order_by("-id")
            .first()
        )

    @staticmethod
    def crear(user) -> ParametrizacionAgenteSesion:
        return ParametrizacionAgenteSesion.objects.create(
            usuario=user,
            estado=EstadoParametrizacionAgente.EN_CURSO,
            slots=slots_vacios(),
            interacciones_usadas=0,
        )

    @staticmethod
    def obtener_o_crear_en_curso(user) -> ParametrizacionAgenteSesion:
        existente = ParametrizacionAgenteRepo.obtener_en_curso(user)
        if existente is not None:
            return existente
        try:
            db_alias = resolve_tenant_db_alias(user)
            with transaction.atomic(using=db_alias):
                return ParametrizacionAgenteRepo.crear(user)
        except IntegrityError:
            recuperada = ParametrizacionAgenteRepo.obtener_en_curso(user)
            if recuperada is None:
                raise
            return recuperada

    @staticmethod
    def tiene_mensajes(sesion: ParametrizacionAgenteSesion) -> bool:
        return sesion.mensajes.exists()

    @staticmethod
    def agregar_mensaje(
        sesion: ParametrizacionAgenteSesion,
        rol: str,
        contenido: str,
        metadata: dict[str, Any] | None = None,
    ) -> ParametrizacionAgenteMensaje:
        return ParametrizacionAgenteMensaje.objects.create(
            sesion=sesion,
            rol=rol,
            contenido=contenido,
            metadata=metadata or {},
        )

    @staticmethod
    def listar_mensajes(
        sesion: ParametrizacionAgenteSesion,
    ) -> list[dict[str, Any]]:
        filas = sesion.mensajes.order_by("id").values(
            "id", "rol", "contenido", "metadata", "created_at"
        )
        return [
            {
                "id": fila["id"],
                "rol": fila["rol"],
                "contenido": fila["contenido"],
                "metadata": fila["metadata"] or {},
                "created_at": fila["created_at"].isoformat(),
            }
            for fila in filas
        ]

    @staticmethod
    def guardar_slots(sesion: ParametrizacionAgenteSesion, slots: dict[str, Any]):
        sesion.slots = slots
        sesion.save(update_fields=["slots", "updated_at"])

    @staticmethod
    def consumir_interaccion(
        sesion: ParametrizacionAgenteSesion,
        limite: int,
    ) -> int | None:
        actualizado = ParametrizacionAgenteSesion.objects.filter(
            pk=sesion.pk,
            interacciones_usadas__lt=limite,
        ).update(interacciones_usadas=F("interacciones_usadas") + 1)
        if not actualizado:
            return None
        sesion.refresh_from_db(fields=["interacciones_usadas"])
        return int(sesion.interacciones_usadas or 0)

    @staticmethod
    def reembolsar_interaccion(sesion: ParametrizacionAgenteSesion) -> None:
        ParametrizacionAgenteSesion.objects.filter(
            pk=sesion.pk,
            interacciones_usadas__gt=0,
        ).update(interacciones_usadas=F("interacciones_usadas") - 1)
        sesion.refresh_from_db(fields=["interacciones_usadas"])

    @staticmethod
    def tomar_propuesta_pendiente(
        sesion: ParametrizacionAgenteSesion,
    ) -> list[dict[str, Any]]:
        db_alias = resolve_tenant_db_alias()
        with transaction.atomic(using=db_alias):
            bloqueada = (
                ParametrizacionAgenteSesion.objects.select_for_update().get(
                    pk=sesion.pk
                )
            )
            slots = leer_slots(bloqueada.slots)
            propuesta = slots.get("propuesta_pendiente")
            acciones = list((propuesta or {}).get("actions") or [])
            slots["propuesta_pendiente"] = None
            bloqueada.slots = slots
            bloqueada.save(update_fields=["slots", "updated_at"])
            sesion.slots = bloqueada.slots
        return acciones

    @staticmethod
    def finalizar(sesion: ParametrizacionAgenteSesion) -> None:
        sesion.estado = EstadoParametrizacionAgente.FINALIZADA
        sesion.save(update_fields=["estado", "updated_at"])

    @staticmethod
    def slots(sesion: ParametrizacionAgenteSesion) -> dict[str, Any]:
        return leer_slots(sesion.slots)


ROL_USUARIO = RolParametrizacionAgente.USER
ROL_ASISTENTE = RolParametrizacionAgente.ASSISTANT
