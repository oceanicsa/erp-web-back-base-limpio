"""CRUD de conversaciones y mensajes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict

from django.contrib.auth.models import AbstractUser
from django.db.models import OuterRef, Subquery

from ewoa.ia.errors.errores_ia import IaError
from ewoa.ia.models import IaConversacion, IaMensaje, IaModuloActivo, IaRolMensaje

if TYPE_CHECKING:
    pass


class IaSessionService:
    @staticmethod
    def listar_conversaciones(user: AbstractUser):
        ultimo = (
            IaMensaje.objects.filter(conversacion_id=OuterRef("pk"))
            .order_by("-created_at", "-id")
            .values("contenido")[:1]
        )
        return (
            IaConversacion.objects.filter(usuario=user)
            .annotate(ultimo_mensaje_texto=Subquery(ultimo))
            .order_by("-updated_at", "-id")
        )

    @staticmethod
    def parse_conversacion_id(pk: Any) -> int:
        try:
            return int(pk)
        except (TypeError, ValueError) as exc:
            raise IaError(
                code="IA_007",
                message="La conversación no existe.",
                solution="Verifique el identificador de la sesión de chat.",
                field="conversacion_id",
                status_code=404,
            ) from exc

    @staticmethod
    def crear_conversacion(
        user: AbstractUser,
        *,
        modulo_activo: str = IaModuloActivo.GENERAL,
        titulo: str = "",
    ) -> Dict[str, Any]:
        conversacion = IaConversacion.objects.create(
            usuario=user,
            modulo_activo=modulo_activo or IaModuloActivo.GENERAL,
            titulo=(titulo or "").strip()[:200],
        )
        return {
            "message": "Conversación creada",
            "data": {
                "id": conversacion.id,
                "modulo_activo": conversacion.modulo_activo,
                "titulo": conversacion.titulo,
            },
        }

    @staticmethod
    def obtener_conversacion(
        user: AbstractUser, conversacion_id: int
    ) -> IaConversacion:
        try:
            return IaConversacion.objects.prefetch_related("mensajes").get(
                pk=conversacion_id, usuario=user
            )
        except IaConversacion.DoesNotExist as exc:
            raise IaError(
                code="IA_007",
                message="La conversación no existe.",
                solution="Verifique el identificador de la sesión de chat.",
                field="conversacion_id",
                status_code=404,
            ) from exc

    @staticmethod
    def eliminar_conversacion(
        user: AbstractUser, conversacion_id: int
    ) -> Dict[str, Any]:
        conversacion = IaSessionService.obtener_conversacion(user, conversacion_id)
        conversacion.delete()
        return {"message": "Conversación eliminada"}

    @staticmethod
    def historial_para_microservicio(conversacion: IaConversacion, *, limite: int = 10):
        mensajes = conversacion.mensajes.order_by("-created_at", "-id")[:limite]
        out = []
        for msg in reversed(list(mensajes)):
            if (msg.metadata or {}).get("tipo") == "bienvenida":
                continue
            if msg.rol in (IaRolMensaje.USER, IaRolMensaje.ASSISTANT):
                out.append({"rol": msg.rol, "contenido": msg.contenido})
        return out
