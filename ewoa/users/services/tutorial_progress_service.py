from __future__ import annotations

import logging
from typing import Any

from django.contrib.auth.models import AbstractBaseUser
from django.db import DatabaseError, IntegrityError, ProgrammingError
from django.db.models import F
from django.utils import timezone

from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.users.models import TutorialModuleChoices, UsuarioTutorialProgreso

logger = logging.getLogger(__name__)

MAX_ONBOARDING_AUTO_PROMPTS = 3

MODULE_FIELD_MAP: dict[str, dict[str, str]] = {
    TutorialModuleChoices.ONBOARDING: {
        "step_id": "onboarding_step_id",
        "completed": "onboarding_completed",
    },
    TutorialModuleChoices.PRODUCTOS: {
        "step_id": "productos_step_id",
        "completed": "productos_completed",
        "product_id": "productos_product_id",
    },
    TutorialModuleChoices.FACTURA: {
        "step_id": "factura_step_id",
        "completed": "factura_completed",
    },
    TutorialModuleChoices.INFORMES: {
        "step_id": "informes_step_id",
        "completed": "informes_completed",
    },
    TutorialModuleChoices.POS: {
        "step_id": "pos_step_id",
        "completed": "pos_completed",
    },
    TutorialModuleChoices.CXC: {
        "step_id": "cxc_step_id",
        "completed": "cxc_completed",
    },
}

ALL_MODULE_KEYS = tuple(MODULE_FIELD_MAP.keys())


class TutorialSchemaNotReady(Exception):
    """Tabla usuario_tutorial_progreso aún no migrada en el tenant."""


def _is_missing_tutorial_table(exc: BaseException) -> bool:
    """Detecta tabla ausente vía SQLSTATE 42P01 o mensaje de fallback."""
    pgcode = getattr(exc, "pgcode", None)
    if pgcode is None and getattr(exc, "__cause__", None) is not None:
        pgcode = getattr(exc.__cause__, "pgcode", None)
    if pgcode == "42P01":
        return True
    sqlstate = getattr(exc, "sqlstate", None)
    if sqlstate == "42P01":
        return True

    msg = str(exc).lower()
    return (
        "usuario_tutorial_progreso" in msg
        or ("does not exist" in msg and "tutorial" in msg)
        or ("undefinedtable" in msg and "tutorial" in msg)
    )


def empty_progress_payload() -> dict[str, Any]:
    """Respuesta segura cuando el schema del tenant aún no tiene la tabla.

    ``should_show_onboarding_prompt`` queda en False para evitar bucles de
    onboarding en el front mientras el PATCH no puede persistir.
    """
    now = timezone.now().isoformat()
    return {
        "onboarding_prompt_views": 0,
        "should_show_onboarding_prompt": False,
        "modules": {
            module_key: {
                "step_id": "welcome",
                "completed": False,
                "updated_at": now,
                **(
                    {"product_id": None}
                    if module_key == TutorialModuleChoices.PRODUCTOS
                    else {}
                ),
            }
            for module_key in ALL_MODULE_KEYS
        },
        "updated_at": now,
        "schema_pending": True,
    }


def get_or_create_progress(user: AbstractBaseUser) -> UsuarioTutorialProgreso:
    try:
        progress, _ = UsuarioTutorialProgreso.objects.get_or_create(usuario=user)
        return progress
    except ProgrammingError as exc:
        if _is_missing_tutorial_table(exc):
            logger.info(
                "Tutorial diferido: tabla usuario_tutorial_progreso ausente "
                "(tenant en migrate) user=%s",
                getattr(user, "pk", None),
            )
            raise TutorialSchemaNotReady from exc
        raise


def _module_payload(
    progress: UsuarioTutorialProgreso, module_key: str
) -> dict[str, Any]:
    fields = MODULE_FIELD_MAP[module_key]
    payload: dict[str, Any] = {
        "step_id": getattr(progress, fields["step_id"]),
        "completed": getattr(progress, fields["completed"]),
        "updated_at": progress.updated_at.isoformat() if progress.updated_at else None,
    }
    if module_key == TutorialModuleChoices.PRODUCTOS:
        payload["product_id"] = progress.productos_product_id
    return payload


def serialize_progress(progress: UsuarioTutorialProgreso) -> dict[str, Any]:
    return {
        "onboarding_prompt_views": progress.onboarding_prompt_views,
        "should_show_onboarding_prompt": (
            progress.onboarding_prompt_views < MAX_ONBOARDING_AUTO_PROMPTS
        ),
        "modules": {
            module_key: _module_payload(progress, module_key)
            for module_key in ALL_MODULE_KEYS
        },
        "updated_at": progress.updated_at.isoformat() if progress.updated_at else None,
    }


@atomic_tenant
def record_onboarding_prompt_view(user: AbstractBaseUser) -> UsuarioTutorialProgreso:
    try:
        progress = (
            UsuarioTutorialProgreso.objects.select_for_update()
            .filter(usuario=user)
            .first()
        )
        if progress is None:
            progress = get_or_create_progress(user)
            progress = UsuarioTutorialProgreso.objects.select_for_update().get(
                pk=progress.pk
            )
    except ProgrammingError as exc:
        if _is_missing_tutorial_table(exc):
            raise TutorialSchemaNotReady from exc
        raise

    if progress.onboarding_prompt_views >= MAX_ONBOARDING_AUTO_PROMPTS:
        return progress

    try:
        UsuarioTutorialProgreso.objects.filter(
            pk=progress.pk,
            onboarding_prompt_views__lt=MAX_ONBOARDING_AUTO_PROMPTS,
        ).update(
            onboarding_prompt_views=F("onboarding_prompt_views") + 1,
            updated_at=timezone.now(),
        )
        progress.refresh_from_db(fields=["onboarding_prompt_views", "updated_at"])
    except (ProgrammingError, DatabaseError) as exc:
        if _is_missing_tutorial_table(exc) or "did not affect any rows" in str(exc):
            raise TutorialSchemaNotReady from exc
        raise
    return progress


@atomic_tenant
def dismiss_onboarding_auto_prompt(
    user: AbstractBaseUser,
) -> UsuarioTutorialProgreso:
    """Usuario eligió Explorar: no volver a mostrar el modal automático."""
    try:
        progress = get_or_create_progress(user)
    except ProgrammingError as exc:
        if _is_missing_tutorial_table(exc):
            raise TutorialSchemaNotReady from exc
        raise

    if progress.onboarding_prompt_views >= MAX_ONBOARDING_AUTO_PROMPTS:
        return progress

    progress.onboarding_prompt_views = MAX_ONBOARDING_AUTO_PROMPTS
    try:
        progress.save(
            update_fields=["onboarding_prompt_views", "updated_at"],
        )
    except DatabaseError as exc:
        if _is_missing_tutorial_table(exc):
            raise TutorialSchemaNotReady from exc
        raise
    return progress


def update_module_progress(
    user: AbstractBaseUser,
    *,
    module: str,
    step_id: str | None = None,
    completed: bool | None = None,
    product_id: int | None = None,
) -> UsuarioTutorialProgreso:
    if module not in MODULE_FIELD_MAP:
        raise ValueError(f"Módulo de tutorial inválido: {module}")

    progress = get_or_create_progress(user)
    fields = MODULE_FIELD_MAP[module]
    update_fields: list[str] = ["updated_at"]

    if step_id is not None:
        setattr(progress, fields["step_id"], step_id)
        update_fields.append(fields["step_id"])
    if completed is not None:
        setattr(progress, fields["completed"], completed)
        update_fields.append(fields["completed"])
        if completed and step_id is None:
            setattr(progress, fields["step_id"], "complete")
            update_fields.append(fields["step_id"])

    if module == TutorialModuleChoices.PRODUCTOS and product_id is not None:
        progress.productos_product_id = product_id
        update_fields.append("productos_product_id")

    if module == TutorialModuleChoices.ONBOARDING and completed:
        progress.onboarding_prompt_views = MAX_ONBOARDING_AUTO_PROMPTS
        update_fields.append("onboarding_prompt_views")

    update_fields = list(dict.fromkeys(update_fields))

    try:
        progress.save(update_fields=update_fields)
    except DatabaseError as exc:
        if "did not affect any rows" in str(exc).lower():
            # Race post-provision: reintentar insert; si ya existe, reaplicar.
            field_values = {
                f: getattr(progress, f) for f in update_fields if f != "updated_at"
            }
            progress.pk = None
            progress._state.adding = True
            try:
                progress.save()
            except IntegrityError:
                existing = UsuarioTutorialProgreso.objects.get(usuario=user)
                for fname, value in field_values.items():
                    setattr(existing, fname, value)
                existing.save(update_fields=list(field_values.keys()) + ["updated_at"])
                return existing
            except ProgrammingError as pe:
                if _is_missing_tutorial_table(pe):
                    raise TutorialSchemaNotReady from pe
                raise
            return progress
        if _is_missing_tutorial_table(exc):
            raise TutorialSchemaNotReady from exc
        raise
    except ProgrammingError as exc:
        if _is_missing_tutorial_table(exc):
            raise TutorialSchemaNotReady from exc
        raise
    return progress


def reset_module_progress(
    user: AbstractBaseUser, module: str
) -> UsuarioTutorialProgreso:
    if module not in MODULE_FIELD_MAP:
        raise ValueError(f"Módulo de tutorial inválido: {module}")

    progress = get_or_create_progress(user)
    fields = MODULE_FIELD_MAP[module]
    setattr(progress, fields["step_id"], "welcome")
    setattr(progress, fields["completed"], False)
    update_fields = [fields["step_id"], fields["completed"], "updated_at"]

    if module == TutorialModuleChoices.PRODUCTOS:
        progress.productos_product_id = None
        update_fields.append("productos_product_id")

    try:
        progress.save(update_fields=update_fields)
    except (ProgrammingError, DatabaseError) as exc:
        if _is_missing_tutorial_table(exc) or "did not affect any rows" in str(exc):
            raise TutorialSchemaNotReady from exc
        raise
    return progress


def _apply_legacy_module(
    progress: UsuarioTutorialProgreso,
    module: str,
    data: dict[str, Any],
) -> list[str]:
    if not data:
        return []

    fields = MODULE_FIELD_MAP[module]
    changed: list[str] = []

    step_id = data.get("step_id") or data.get("stepId")
    if isinstance(step_id, str) and step_id.strip():
        setattr(progress, fields["step_id"], step_id.strip())
        changed.append(fields["step_id"])

    completed = data.get("completed")
    if isinstance(completed, bool):
        setattr(progress, fields["completed"], completed)
        changed.append(fields["completed"])

    if module == TutorialModuleChoices.PRODUCTOS:
        product_id = data.get("product_id")
        if product_id is None:
            product_id = data.get("productId")
        if product_id is not None:
            try:
                progress.productos_product_id = int(product_id)
                changed.append("productos_product_id")
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"product_id inválido en migración tutorial: {product_id!r}"
                ) from exc

    return changed


@atomic_tenant
def migrate_legacy_progress(
    user: AbstractBaseUser,
    payload: dict[str, Any],
) -> UsuarioTutorialProgreso:
    progress = get_or_create_progress(user)
    changed: list[str] = []

    prompt_views = payload.get("onboarding_prompt_views")
    if prompt_views is None:
        legacy_first_login = payload.get("legacy_first_login")
        if legacy_first_login in ("done", "dismissed"):
            prompt_views = MAX_ONBOARDING_AUTO_PROMPTS
        elif isinstance(legacy_first_login, dict):
            view_count = legacy_first_login.get("viewCount")
            if isinstance(view_count, int):
                prompt_views = min(view_count, MAX_ONBOARDING_AUTO_PROMPTS)

    if isinstance(prompt_views, int):
        progress.onboarding_prompt_views = max(
            progress.onboarding_prompt_views,
            min(prompt_views, MAX_ONBOARDING_AUTO_PROMPTS),
        )
        changed.append("onboarding_prompt_views")

    modules = payload.get("modules") or {}
    if isinstance(modules, dict):
        for module_key in ALL_MODULE_KEYS:
            module_data = modules.get(module_key)
            if isinstance(module_data, dict):
                changed.extend(_apply_legacy_module(progress, module_key, module_data))

    for module_key in ALL_MODULE_KEYS:
        legacy = payload.get(module_key)
        if isinstance(legacy, dict):
            changed.extend(_apply_legacy_module(progress, module_key, legacy))

    if changed:
        changed.append("updated_at")
        progress.updated_at = timezone.now()
        progress.save(update_fields=list(dict.fromkeys(changed)))

    return progress
