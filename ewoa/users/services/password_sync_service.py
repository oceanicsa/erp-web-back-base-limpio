"""Sincronización de contraseña entre cuentas con el mismo correo base (multi-empresa)."""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db.models import Q

from ewoa.users.utils import sync_user_to_company_db

User = get_user_model()


def email_base_from_user_email(email_value: str) -> str:
    current = (email_value or "").strip().lower()
    if "_" in current:
        prefix, rest = current.split("_", 1)
        if prefix.isdigit():
            return rest
    return current


def usuarios_mismo_correo_base(email_base: str):
    email_base = (email_base or "").strip().lower()
    if not email_base:
        return User.all_objects.none()
    return User.all_objects.filter(
        Q(email__iexact=email_base) | Q(email__iendswith="_" + email_base),
        is_deleted=False,
    )


def propagar_password_hash_mismo_correo(user) -> int:
    """
    Tras set_password() en `user`, copia el mismo hash a todas las cuentas
    con el mismo correo base y sincroniza cada una a su BD de empresa.
    """
    email_base = email_base_from_user_email(getattr(user, "email", "") or "")
    if not email_base:
        sync_user_to_company_db(user)
        return 0

    same_email_users = usuarios_mismo_correo_base(email_base).exclude(id=user.id)
    updated = 0
    for related_user in same_email_users:
        related_user.password = user.password
        related_user.save(update_fields=["password"])
        sync_user_to_company_db(related_user)
        updated += 1
    sync_user_to_company_db(user)
    return updated


def sincronizar_password_mismo_correo(email: str, password: str) -> dict:
    """
    Establece la misma contraseña en todas las cuentas activas del correo base.
    Retorna resumen de cuentas actualizadas.
    """
    email_base = email_base_from_user_email(email)
    if not email_base or "@" not in email_base:
        raise ValueError("Debe indicar un correo válido.")

    users = list(usuarios_mismo_correo_base(email_base).order_by("id"))
    if not users:
        raise ValueError(f"No hay usuarios activos para el correo {email_base}.")

    anchor = next((u for u in users if u.is_active), users[0])
    anchor.set_password(password)
    anchor.save(update_fields=["password"])
    siblings = propagar_password_hash_mismo_correo(anchor)

    return {
        "email_base": email_base,
        "anchor_user_id": anchor.id,
        "anchor_email": anchor.email,
        "cuentas_relacionadas": len(users),
        "cuentas_actualizadas_por_hash": siblings + 1,
        "empresa_ids": sorted(
            {u.empresa_id for u in users if getattr(u, "empresa_id", None)}
        ),
    }
