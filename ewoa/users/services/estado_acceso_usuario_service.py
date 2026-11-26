"""Estado de acceso / activación de usuarios para listados y reenvío de correo."""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db.models import Q

from ewoa.users.restablecer_pass import RestablecerPass, RestablecerPassChoices

User = get_user_model()


def email_base_from_user_email(email_value: str) -> str:
    current = (email_value or "").strip().lower()
    if "_" in current:
        return current.split("_", 1)[1]
    return current


def _otros_usuarios_mismo_correo(user) -> bool:
    email_base = email_base_from_user_email(getattr(user, "email", "") or "")
    if not email_base:
        return False
    return (
        User.all_objects.filter(
            Q(email__iexact=email_base) | Q(email__iendswith="_" + email_base),
            is_deleted=False,
        )
        .exclude(pk=user.pk)
        .exists()
    )


def resolve_estado_acceso_usuario(user) -> dict:
    """
    Devuelve etiqueta, código y si aplica reenvío de correo de bienvenida/activación.
    """
    if not getattr(user, "is_active", True):
        return {
            "estado_acceso": "Inactivo",
            "estado_acceso_codigo": "inactivo",
            "puede_reenviar_activacion": False,
        }

    if getattr(user, "last_login", None):
        return {
            "estado_acceso": "Ha ingresado",
            "estado_acceso_codigo": "ha_ingresado",
            "puede_reenviar_activacion": False,
        }

    activacion_procesada = (
        RestablecerPass.objects.using("default")
        .filter(
            user_id=user.pk,
            es_activacion_inicial=True,
            estado=RestablecerPassChoices.PROCESADO,
        )
        .exists()
    )
    if activacion_procesada:
        return {
            "estado_acceso": "Contraseña asignada",
            "estado_acceso_codigo": "contrasena_sin_ingreso",
            "puede_reenviar_activacion": False,
        }

    if _otros_usuarios_mismo_correo(user):
        return {
            "estado_acceso": "Invitado (contraseña Unno)",
            "estado_acceso_codigo": "invitado_existente",
            "puede_reenviar_activacion": True,
        }

    return {
        "estado_acceso": "Pendiente activación",
        "estado_acceso_codigo": "pendiente_activacion",
        "puede_reenviar_activacion": True,
    }


def cancelar_tokens_activacion_pendientes(user) -> None:
    RestablecerPass.objects.using("default").filter(
        user_id=user.pk,
        es_activacion_inicial=True,
        estado=RestablecerPassChoices.PENDIENTE,
    ).update(estado=RestablecerPassChoices.CANCELADO)


def incluye_enlace_activacion_para_usuario(user) -> bool:
    """True si el correo debe llevar enlace de crear contraseña (primer acceso global)."""
    return not _otros_usuarios_mismo_correo(user)
