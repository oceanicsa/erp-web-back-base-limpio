"""
Provisionamiento de usuarios con acceso a todas las empresas (actuales y futuras).
"""

from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Q

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.users.services.user_role_service import (
    UserRoleType,
    resolve_role_configuration,
)
from ewoa.users.utils import (
    asignar_bodega_desde_empresa_tenant,
    finalizar_asignacion_empresa_bodega_usuarios,
    sync_user_to_company_db,
)

logger = logging.getLogger(__name__)
User = get_user_model()


def _email_soporte_oceanic_config() -> str:
    from django.conf import settings

    return (
        (
            getattr(settings, "OCEANIC_SOPORTE_EMAIL", None)
            or "oceanicsoporte@oceanicsa.com"
        )
        .strip()
        .lower()
    )


def _password_soporte_oceanic_config() -> str | None:
    from django.conf import settings

    return getattr(settings, "OCEANIC_SOPORTE_PASSWORD", None) or None


def _plantilla_soporte_referencia():
    """Plantilla global ``oceanicsoporte`` (contraseña de referencia del equipo)."""
    return obtener_usuario_plantilla_global(_email_soporte_oceanic_config())


def _hash_password_plantilla_soporte_referencia() -> str | None:
    """Hash Django de la plantilla soporte, si ya existe en default."""
    ref = _plantilla_soporte_referencia()
    if ref and ref.password:
        return ref.password
    return None


def _sincronizar_password_plantilla_oceanic_con_soporte(plantilla) -> bool:
    """
    Alinea plantillas desarrollo/implementación/comercial con el hash de soporte.

    No usa ``OCEANIC_SOPORTE_PASSWORD``: replica la clave ya vigente en BD.
    """
    if not plantilla:
        return False
    email_base = email_base_desde_valor(getattr(plantilla, "email", "") or "")
    if email_base == _email_soporte_oceanic_config():
        return False
    ref = _plantilla_soporte_referencia()
    if not ref or not ref.password or ref.pk == plantilla.pk:
        return False
    if plantilla.password == ref.password:
        return False
    plantilla.password = ref.password
    plantilla.save(update_fields=["password"])
    return True


def _emails_plantillas_oceanic_servicio() -> tuple[str, ...]:
    """Correos plantilla (acceso_todas_empresas) auto-creados al provisionar empresas."""
    from django.conf import settings

    extra = getattr(settings, "OCEANIC_SERVICIO_GLOBAL_EMAILS", None)
    if extra:
        ordenados: list[str] = []
        for item in extra:
            correo = (item or "").strip().lower()
            if correo and correo not in ordenados:
                ordenados.append(correo)
        if ordenados:
            return tuple(ordenados)

    soporte = _email_soporte_oceanic_config()
    dominio = soporte.split("@", 1)[1] if "@" in soporte else "oceanicsa.com"
    candidatos = (
        soporte,
        f"oceanicdesarrollo@{dominio}",
        f"oceanicimplementacion@{dominio}",
        f"oceaniccomercial@{dominio}",
    )
    vistos: set[str] = set()
    unicos: list[str] = []
    for correo in candidatos:
        if correo not in vistos:
            vistos.add(correo)
            unicos.append(correo)
    return tuple(unicos)


def email_base_desde_valor(email_value: str) -> str:
    """Correo lógico sin prefijo empresa_N_."""
    current = (email_value or "").strip().lower()
    if "_" in current:
        prefix, rest = current.split("_", 1)
        if prefix.isdigit():
            return rest
    return current


def username_base_desde_email(email_base: str) -> str:
    correo = (email_base or "").strip().lower()
    if "@" not in correo:
        return correo
    return correo.split("@", 1)[0]


def credenciales_prefijadas_por_empresa(
    empresa_id: int | None, email_base: str, username_base: str
) -> tuple[str, str]:
    if empresa_id is not None:
        return f"{empresa_id}_{username_base}", f"{empresa_id}_{email_base}"
    return username_base, email_base


def _filtro_correo_base(email_base: str) -> Q:
    email_base = (email_base or "").strip().lower()
    return Q(email__iexact=email_base) | Q(email__iendswith="_" + email_base)


def usuario_tiene_acceso_global(user) -> bool:
    email_base = email_base_desde_valor(getattr(user, "email", "") or "")
    if not email_base:
        return False
    return (
        User.all_objects.filter(
            acceso_todas_empresas=True,
            is_deleted=False,
        )
        .filter(_filtro_correo_base(email_base))
        .exists()
    )


def es_cuenta_servicio_global_en_empresa(user) -> bool:
    """True si es la copia prefijada de un usuario con acceso global a todas las empresas."""
    if not getattr(user, "empresa_id", None):
        return False
    if getattr(user, "acceso_todas_empresas", False):
        return False
    email_base = email_base_desde_valor(getattr(user, "email", "") or "")
    if not email_base:
        return False
    return (
        User.all_objects.filter(
            acceso_todas_empresas=True,
            is_deleted=False,
        )
        .filter(_filtro_correo_base(email_base))
        .exists()
    )


def es_cuenta_equipo_oceanic(user) -> bool:
    """Cuenta de soporte/desarrollo/implementación/comercial (tenant o plantilla)."""
    if not user:
        return False
    if getattr(user, "acceso_todas_empresas", False):
        return True
    if es_cuenta_servicio_global_en_empresa(user):
        return True
    email_base = email_base_desde_valor(getattr(user, "email", "") or "")
    if email_base in _emails_plantillas_oceanic_servicio():
        return True
    uname = (
        (getattr(user, "username_sin_prefijo", None) or getattr(user, "username", ""))
        .strip()
        .lower()
    )
    if not uname:
        return False
    for correo in _emails_plantillas_oceanic_servicio():
        if username_base_desde_email(correo) == uname:
            return True
    return False


def usuario_puede_ver_cuentas_equipo_oceanic(user) -> bool:
    """True si el usuario logueado es del equipo Oceanic (ve cuentas de servicio)."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False):
        return True
    if getattr(user, "acceso_todas_empresas", False):
        return True
    if usuario_tiene_acceso_global(user):
        return True
    email_base = email_base_desde_valor(getattr(user, "email", "") or "")
    return email_base in _emails_plantillas_oceanic_servicio()


def q_excluir_cuentas_servicio_global() -> Q:
    """Q para excluir copias prefijadas de usuarios de soporte global."""
    bases: set[str] = set()
    for email in (
        User.all_objects.filter(acceso_todas_empresas=True, is_deleted=False)
        .values_list("email", flat=True)
        .distinct()
    ):
        base = email_base_desde_valor(email)
        if base:
            bases.add(base)
    if not bases:
        return Q(pk__in=[])
    excluir = Q()
    for base in bases:
        excluir |= Q(email__iendswith="_" + base)
    return excluir


def obtener_usuario_plantilla_global(email_base: str):
    email_base = (email_base or "").strip().lower()
    if not email_base:
        return None
    return (
        User.all_objects.filter(
            acceso_todas_empresas=True,
            is_deleted=False,
        )
        .filter(_filtro_correo_base(email_base))
        .order_by("empresa_id", "id")
        .first()
    )


def _empresas_activas_con_bd(*, solo_bd_local: bool = False):
    empresas = (
        SuscriptorEmpresa.objects.using("default")
        .filter(activo=True)
        .exclude(bd_schema__isnull=True)
        .exclude(bd_schema="")
        .order_by("id")
    )
    if not solo_bd_local:
        return empresas

    locales = []
    for empresa in empresas:
        if _empresa_tiene_bd_disponible(int(empresa.id)):
            locales.append(empresa)
    return locales


def _empresa_tiene_bd_disponible(empresa_id: int) -> bool:
    """True solo si la BD tenant resuelve y acepta conexión (evita ruido con RDS en local)."""
    try:
        from django.conf import settings
        from django.db import connections

        from ewoa.core.services.company_db_resolver import get_company_db_name

        db_name = get_company_db_name(empresa_id)
        if not db_name:
            return False
        db_alias = f"empresa_{empresa_id}"
        if db_alias not in settings.DATABASES:
            known = {(cfg or {}).get("NAME") for cfg in settings.DATABASES.values()}
            if db_name not in known:
                return False
        conn = connections[db_alias]
        conn.ensure_connection()
        with conn.cursor() as cursor:
            cursor.execute("SELECT 1")
        return True
    except Exception as exc:  # noqa: BLE001
        logger.debug(
            "BD no disponible para empresa %s: %s",
            empresa_id,
            exc,
        )
        return False
    finally:
        try:
            from django.db import connections

            db_alias = f"empresa_{empresa_id}"
            if db_alias in connections:
                connections[db_alias].close()
        except Exception:  # noqa: BLE001
            pass


@dataclass
class ProvisionEmpresaResult:
    empresa_id: int
    created: bool = False
    skipped: bool = False
    error: str = ""
    user_id: int | None = None


def _role_administrador():
    return resolve_role_configuration(
        role_type=UserRoleType.ADMINISTRADOR,
        groups=[],
        user_permissions=[],
    )


def _password_efectivo(plantilla, password: str | None) -> str | None:
    if password:
        return password
    if plantilla and plantilla.password:
        return None
    return secrets.token_urlsafe(32)


@transaction.atomic
def _upsert_plantilla_global(
    *,
    email_base: str,
    username_base: str,
    password: str | None,
    name: str | None,
    first_name: str,
    last_name: str,
):
    plantilla = obtener_usuario_plantilla_global(email_base)
    display_name = (name or "").strip() or username_base
    role_config = _role_administrador()

    if plantilla:
        plantilla.username = username_base
        plantilla.email = email_base
        plantilla.name = display_name
        if first_name:
            plantilla.first_name = first_name
        if last_name:
            plantilla.last_name = last_name
        plantilla.empresa = None
        plantilla.acceso_todas_empresas = True
        plantilla.is_deleted = False
        plantilla.is_active = True
        plantilla.is_staff = role_config.is_staff
        plantilla.is_superuser = role_config.is_superuser
        if password:
            plantilla.set_password(password)
        plantilla.save()
        return plantilla

    conflicto = User.all_objects.filter(
        Q(email__iexact=email_base) | Q(username__iexact=username_base)
    ).first()
    if conflicto and not getattr(conflicto, "is_deleted", False):
        if getattr(conflicto, "acceso_todas_empresas", False):
            return conflicto
        raise ValueError(
            f"Ya existe un usuario con el correo {email_base} sin acceso global. "
            "Use otro correo o elimine/desactive el usuario existente."
        )

    ref_hash = _hash_password_plantilla_soporte_referencia()
    plantilla = User(
        username=username_base,
        email=email_base,
        name=display_name,
        first_name=first_name or "",
        last_name=last_name or "",
        empresa=None,
        acceso_todas_empresas=True,
        is_active=True,
        is_staff=role_config.is_staff,
        is_superuser=role_config.is_superuser,
    )
    if password:
        plantilla.set_password(password)
    elif ref_hash:
        plantilla.password = ref_hash
    else:
        plantilla.set_password(secrets.token_urlsafe(32))
    plantilla.save()
    return plantilla


def _bodega_id_de_otro_usuario_empresa(
    empresa_id: int, *, excluir_user_id: int | None = None
) -> int | None:
    """
    Bodega ya usada por otro usuario de la misma empresa en default
    (típicamente el admin recién provisionado).
    """
    qs = (
        User.all_objects.filter(
            empresa_id=empresa_id,
            is_deleted=False,
            is_active=True,
            bodega_id__isnull=False,
        )
        .order_by("-is_superuser", "-is_staff", "id")
        .values_list("bodega_id", flat=True)
    )
    if excluir_user_id is not None:
        qs = qs.exclude(pk=excluir_user_id)
    bodega_id = qs.first()
    return int(bodega_id) if bodega_id else None


def _asignar_bodega_preferente(usuario, empresa_id: int) -> bool:
    """
    1) Misma bodega que el admin/otro usuario de la empresa (default).
    2) Fallback: bodega activa del tenant.
    """
    sibling_bodega_id = _bodega_id_de_otro_usuario_empresa(
        empresa_id, excluir_user_id=getattr(usuario, "pk", None)
    )
    if sibling_bodega_id and getattr(usuario, "bodega_id", None) != sibling_bodega_id:
        usuario.bodega_id = sibling_bodega_id
        usuario.save(update_fields=["bodega_id"])
        return True
    if getattr(usuario, "bodega_id", None):
        return True
    try:
        return bool(asignar_bodega_desde_empresa_tenant(usuario, empresa_id))
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Fallback bodega tenant falló (empresa %s, user %s): %s",
            empresa_id,
            getattr(usuario, "username", getattr(usuario, "pk", None)),
            exc,
        )
        return False


def _sincronizar_usuario_global_en_tenant(usuario, empresa_id: int) -> None:
    """
    Copia el usuario a la BD tenant (sync temprano, sin empresa_id/bodega_id).

    La asignación de empresa_id + bodega_id en tenant es el paso final
    ``finalizar_asignacion_empresa_bodega_usuarios`` tras terminar migrate/sync.
    """
    try:
        _asignar_bodega_preferente(usuario, empresa_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Asignación de bodega falló (empresa %s, user %s): %s",
            empresa_id,
            getattr(usuario, "username", usuario.pk),
            exc,
        )
    try:
        sync_user_to_company_db(usuario)
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Sync usuario en BD tenant falló (empresa %s, user %s): %s",
            empresa_id,
            getattr(usuario, "username", usuario.pk),
            exc,
        )


def _asegurar_empresa_id_en_default(user_id: int, empresa_id: int) -> None:
    """
    Fuerza ``empresa_id`` en BD default (login).
    Evita filas ``344_…`` sin empresa tras altas parciales / SET_NULL.
    """
    from django.db import connection

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE users_user
                SET empresa_id = %s
                WHERE id = %s
                  AND (empresa_id IS NULL OR empresa_id <> %s)
                """,
                [empresa_id, user_id, empresa_id],
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "No se pudo forzar empresa_id=%s en user id=%s: %s",
            empresa_id,
            user_id,
            exc,
        )


def _reparar_usuarios_prefijo_sin_empresa(empresa_id: int) -> int:
    """Asigna empresa_id a cualquier ``{id}_*`` que haya quedado huérfano."""
    from django.db import connection

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE users_user
                SET empresa_id = %s
                WHERE empresa_id IS NULL
                  AND (
                    username LIKE %s
                    OR email LIKE %s
                  )
                  AND COALESCE(is_deleted, FALSE) = FALSE
                """,
                [
                    empresa_id,
                    f"{empresa_id}_%",
                    f"{empresa_id}_%",
                ],
            )
            return cursor.rowcount or 0
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "No se pudieron reparar usuarios prefijo sin empresa (%s): %s",
            empresa_id,
            exc,
        )
        return 0


def _aplicar_password_desde_plantilla(
    usuario, *, plantilla, password_plain: str | None
) -> bool:
    """
    Aplica contraseña al usuario prefijado.
    - Si hay password en claro, hashea con set_password.
    - Si no, reutiliza el hash de la plantilla (misma clave de soporte).
    Retorna True si cambió el password y hay que guardar.
    """
    if password_plain:
        usuario.set_password(password_plain)
        return True
    if plantilla and plantilla.password and usuario.password != plantilla.password:
        usuario.password = plantilla.password
        return True
    return False


def _vincular_usuario_global_a_empresa(
    *,
    usuario,
    plantilla,
    empresa: SuscriptorEmpresa,
    password_plain: str | None,
    role_config,
    username_base: str,
    prefixed_username: str,
    prefixed_email: str,
) -> list[str]:
    """
    Garantiza vínculo usable en login: empresa_id, activo, password = plantilla.
    Retorna campos a persistir si hace falta un save parcial.
    """
    changed_fields: list[str] = []

    if usuario.username != prefixed_username:
        usuario.username = prefixed_username
        changed_fields.append("username")
    if (usuario.email or "").lower() != prefixed_email.lower():
        usuario.email = prefixed_email
        changed_fields.append("email")
    if usuario.empresa_id != empresa.id:
        usuario.empresa = empresa
        usuario.empresa_id = empresa.id
        changed_fields.append("empresa_id")
    if getattr(usuario, "acceso_todas_empresas", False):
        usuario.acceso_todas_empresas = False
        changed_fields.append("acceso_todas_empresas")
    if getattr(usuario, "is_deleted", False):
        usuario.is_deleted = False
        changed_fields.append("is_deleted")
    if not usuario.is_active:
        usuario.is_active = True
        changed_fields.append("is_active")

    desired_name = plantilla.name or username_base
    if (usuario.name or "") != desired_name:
        usuario.name = desired_name
        changed_fields.append("name")
    if (usuario.first_name or "") != (plantilla.first_name or ""):
        usuario.first_name = plantilla.first_name or ""
        changed_fields.append("first_name")
    if (usuario.last_name or "") != (plantilla.last_name or ""):
        usuario.last_name = plantilla.last_name or ""
        changed_fields.append("last_name")

    if usuario.is_staff != role_config.is_staff:
        usuario.is_staff = role_config.is_staff
        changed_fields.append("is_staff")
    if usuario.is_superuser != role_config.is_superuser:
        usuario.is_superuser = role_config.is_superuser
        changed_fields.append("is_superuser")

    if _aplicar_password_desde_plantilla(
        usuario, plantilla=plantilla, password_plain=password_plain
    ):
        changed_fields.append("password")

    return changed_fields


def _provisionar_usuario_en_empresa(
    *,
    plantilla,
    empresa: SuscriptorEmpresa,
    password: str | None,
) -> ProvisionEmpresaResult:
    empresa_id = int(empresa.id)
    resultado = ProvisionEmpresaResult(empresa_id=empresa_id)
    tenant_disponible = _empresa_tiene_bd_disponible(empresa_id)
    if not tenant_disponible:
        logger.info(
            "BD tenant aún no disponible para empresa %s; "
            "se crea usuario en default y se omite sync tenant por ahora.",
            empresa_id,
        )

    email_base = email_base_desde_valor(plantilla.email)
    username_base = username_base_desde_email(email_base)
    prefixed_username, prefixed_email = credenciales_prefijadas_por_empresa(
        empresa_id, email_base, username_base
    )

    existente = User.all_objects.filter(email__iexact=prefixed_email).first()
    if existente is None:
        existente = User.all_objects.filter(username__iexact=prefixed_username).first()
    password_plain = _password_efectivo(plantilla, password)
    role_config = _role_administrador()

    try:
        with transaction.atomic(using="default"):
            if existente:
                ya_ok = (
                    existente.is_active
                    and not getattr(existente, "is_deleted", False)
                    and existente.empresa_id == empresa_id
                    and getattr(existente, "bodega_id", None)
                    and existente.password == (plantilla.password or existente.password)
                )
                resultado.skipped = bool(ya_ok)
                resultado.created = False
                usuario = existente
                changed = _vincular_usuario_global_a_empresa(
                    usuario=usuario,
                    plantilla=plantilla,
                    empresa=empresa,
                    password_plain=password_plain,
                    role_config=role_config,
                    username_base=username_base,
                    prefixed_username=prefixed_username,
                    prefixed_email=prefixed_email,
                )
                if changed:
                    usuario.save(update_fields=list(dict.fromkeys(changed)))
                    resultado.skipped = False
            else:
                usuario = User(
                    username=prefixed_username,
                    email=prefixed_email,
                    name=plantilla.name or username_base,
                    first_name=plantilla.first_name or "",
                    last_name=plantilla.last_name or "",
                    empresa=empresa,
                    acceso_todas_empresas=False,
                    is_active=True,
                    is_staff=role_config.is_staff,
                    is_superuser=role_config.is_superuser,
                )
                if not _aplicar_password_desde_plantilla(
                    usuario,
                    plantilla=plantilla,
                    password_plain=password_plain,
                ):
                    # Sin plantilla ni password: generar uno (no debería pasar con plantillas reales).
                    usuario.set_password(secrets.token_urlsafe(32))
                usuario.save()
                resultado.created = True
                resultado.skipped = False

            resultado.user_id = usuario.id

        # Default: bodega. Tenant: sync → users_user → users_user_groups (orden fijo).
        if tenant_disponible:
            try:
                _asignar_bodega_preferente(usuario, empresa_id)
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "No se pudo asignar bodega temprana (empresa %s, user %s): %s",
                    empresa_id,
                    getattr(usuario, "username", usuario.pk),
                    exc,
                )
            _asegurar_usuario_global_en_tenant(
                usuario, empresa_id, role_config, finalizar_bodega=False
            )
        else:
            try:
                _asignar_bodega_preferente(usuario, empresa_id)
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "No se pudo asignar bodega temprana (empresa %s, user %s): %s",
                    empresa_id,
                    getattr(usuario, "username", usuario.pk),
                    exc,
                )
            from ewoa.users.services.user_role_service import (
                assign_role_config_to_user_in_tenant,
            )

            assign_role_config_to_user_in_tenant(usuario, role_config)

        # Último refuerzo: empresa_id + bodega (raw SQL por si el ORM/SET_NULL
        # o un sync parcial dejaron la fila huérfana).
        _asegurar_empresa_id_en_default(usuario.id, empresa_id)
        usuario.refresh_from_db(fields=["bodega_id", "empresa_id"])
        if not usuario.bodega_id:
            _asignar_bodega_preferente(usuario, empresa_id)
        if usuario.empresa_id != empresa_id:
            _asegurar_empresa_id_en_default(usuario.id, empresa_id)

        return resultado
    except IntegrityError as exc:
        resultado.error = str(exc)
        logger.warning(
            "Error de integridad provisionando acceso global en empresa %s: %s",
            empresa_id,
            exc,
        )
        return resultado
    except Exception as exc:  # noqa: BLE001
        resultado.error = str(exc)
        logger.exception(
            "Error provisionando acceso global en empresa %s",
            empresa_id,
        )
        return resultado


def credenciales_soporte_empresa(empresa_id: int) -> tuple[str, str]:
    """``(username, email)`` prefijados de oceanicsoporte para la empresa."""
    email_base = _email_soporte_oceanic_config()
    username_base = username_base_desde_email(email_base)
    return credenciales_prefijadas_por_empresa(
        int(empresa_id), email_base, username_base
    )


def username_soporte_prefijado(empresa_id: int) -> str:
    return credenciales_soporte_empresa(empresa_id)[0]


def _usuario_activo_en_db(
    db_alias: str,
    *,
    user_id: int | None = None,
    username: str | None = None,
    email: str | None = None,
) -> bool:
    qs = User.all_objects.using(db_alias).filter(is_deleted=False, is_active=True)
    if user_id is not None:
        qs = qs.filter(pk=int(user_id))
    elif username:
        qs = qs.filter(username__iexact=username)
    elif email:
        qs = qs.filter(email__iexact=email)
    else:
        return False
    return qs.exists()


def usuario_soporte_existe_en_default(empresa_id: int) -> bool:
    """True si ``{empresa_id}_oceanicsoporte`` está activo en BD default (login)."""
    username, email = credenciales_soporte_empresa(int(empresa_id))
    return _usuario_activo_en_db("default", username=username) or _usuario_activo_en_db(
        "default", email=email
    )


def _usuario_global_oceanic_existe_en_tenant(empresa_id: int, email_base: str) -> bool:
    """True si la copia prefijada del correo base está activa en la BD tenant."""
    from ewoa.core.services.company_db_resolver import get_company_db_name

    db_name = get_company_db_name(int(empresa_id))
    if not db_name or db_name == "default":
        return False
    username_base = username_base_desde_email(email_base)
    username, email = credenciales_prefijadas_por_empresa(
        int(empresa_id), email_base, username_base
    )
    return _usuario_activo_en_db(db_name, username=username) or _usuario_activo_en_db(
        db_name, email=email
    )


def usuario_soporte_existe_en_tenant(empresa_id: int) -> bool:
    """True si ``{empresa_id}_oceanicsoporte`` está activo en la BD tenant."""
    return _usuario_global_oceanic_existe_en_tenant(
        int(empresa_id), _email_soporte_oceanic_config()
    )


def usuario_soporte_existe_en_empresa(empresa_id: int) -> bool:
    """Alias: soporte en default (compatibilidad con callers existentes)."""
    return usuario_soporte_existe_en_default(empresa_id)


def estado_provision_soporte_empresa(empresa_id: int) -> dict:
    """
    Verificación dual obligatoria: default (login) + tenant (ERP).

    ``soporte_ok`` exige ambas cuando el tenant ya está disponible.
    """
    empresa_id = int(empresa_id)
    tenant_disponible = _empresa_tiene_bd_disponible(empresa_id)
    default_ok = usuario_soporte_existe_en_default(empresa_id)
    tenant_ok = (
        usuario_soporte_existe_en_tenant(empresa_id) if tenant_disponible else False
    )
    soporte_ok = default_ok and (tenant_ok if tenant_disponible else True)
    return {
        "empresa_id": empresa_id,
        "username": username_soporte_prefijado(empresa_id),
        "default_ok": default_ok,
        "tenant_ok": tenant_ok,
        "tenant_disponible": tenant_disponible,
        "soporte_ok": soporte_ok,
    }


def _asegurar_usuario_global_en_tenant(
    usuario,
    empresa_id: int,
    role_config,
    *,
    finalizar_bodega: bool = False,
) -> None:
    """Sync + grupos en tenant; reintenta si la fila users_user aún no existe."""
    from ewoa.core.services.company_db_resolver import get_company_db_name
    from ewoa.users.services.user_role_service import (
        assign_role_config_to_user_in_tenant,
    )
    from ewoa.users.utils import sync_user_to_company_db

    db_name = get_company_db_name(int(empresa_id))
    if not db_name or db_name == "default":
        return

    sync_user_to_company_db(usuario, finalizar_empresa_bodega=bool(finalizar_bodega))
    if not _usuario_activo_en_db(
        db_name,
        user_id=int(usuario.pk),
        username=getattr(usuario, "username", None),
    ):
        logger.warning(
            "Reintento sync tenant user=%s empresa_id=%s",
            getattr(usuario, "username", usuario.pk),
            empresa_id,
        )
        sync_user_to_company_db(
            usuario, finalizar_empresa_bodega=bool(finalizar_bodega)
        )

    assign_role_config_to_user_in_tenant(usuario, role_config)


def _asegurar_plantilla_oceanic_por_email(email_base: str):
    """
    Garantiza una plantilla global Oceanic en default (``acceso_todas_empresas``).

    Sin estas filas el alta de empresa no crea ``{empresa_id}_<usuario>``.
    """
    email_base = (email_base or "").strip().lower()
    plantilla = obtener_usuario_plantilla_global(email_base)
    if plantilla:
        _sincronizar_password_plantilla_oceanic_con_soporte(plantilla)
        return plantilla
    username_base = username_base_desde_email(email_base)
    logger.info(
        "Auto-creando plantilla acceso global Oceanic (%s) para empresas nuevas",
        email_base,
    )
    plantilla = _upsert_plantilla_global(
        email_base=email_base,
        username_base=username_base,
        password=_password_soporte_oceanic_config(),
        name=username_base,
        first_name="",
        last_name="",
    )
    _sincronizar_password_plantilla_oceanic_con_soporte(plantilla)
    return plantilla


def asegurar_plantillas_oceanic_servicio() -> list:
    """
    Plantillas soporte, desarrollo, implementación y comercial.

    Contraseña: ``OCEANIC_SOPORTE_PASSWORD`` si está en settings; si no, la misma
    hash que la plantilla ``oceanicsoporte`` ya existente en default.
    """
    return [
        _asegurar_plantilla_oceanic_por_email(correo)
        for correo in _emails_plantillas_oceanic_servicio()
    ]


def asegurar_plantilla_soporte_oceanic():
    """Compat: solo la plantilla de soporte."""
    return _asegurar_plantilla_oceanic_por_email(_email_soporte_oceanic_config())


def asegurar_usuario_soporte_en_empresa(
    empresa: SuscriptorEmpresa,
) -> ProvisionEmpresaResult:
    """Crea o repara ``{empresa_id}_oceanicsoporte`` en default (+ tenant si aplica)."""
    plantilla = asegurar_plantilla_soporte_oceanic()
    resultado = _provisionar_usuario_en_empresa(
        plantilla=plantilla,
        empresa=empresa,
        password=None,
    )
    estado = estado_provision_soporte_empresa(int(empresa.id))
    if not estado["soporte_ok"]:
        resultado.error = resultado.error or (
            f"Soporte incompleto empresa_id={empresa.id}: "
            f"default_ok={estado['default_ok']} "
            f"tenant_ok={estado['tenant_ok']}"
        )
        logger.error(
            "Usuario soporte NO completo empresa_id=%s: %s",
            empresa.id,
            resultado.error,
        )
    else:
        logger.info(
            "Usuario soporte OK empresa_id=%s username=%s default+tenant",
            empresa.id,
            estado["username"],
        )
    return resultado


def provisionar_acceso_global_en_empresa(
    empresa_id: int,
) -> list[ProvisionEmpresaResult]:
    """
    Provisiona todos los usuarios globales activos en una empresa concreta.
    Usado cuando se crea una empresa nueva (callback interno desde admin-back).
    """
    try:
        # Solo columnas mínimas: evita fallar si faltan migraciones recientes
        # en core_suscriptorempresa (p. ej. ia_consultas_activo).
        empresa = (
            SuscriptorEmpresa.objects.using("default")
            .only("id", "activo")
            .filter(id=empresa_id, activo=True)
            .first()
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("No se pudo cargar empresa %s: %s", empresa_id, exc)
        # Fallback raw: basta el id para el FK de users_user.empresa_id
        try:
            from django.db import connection

            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id FROM core_suscriptorempresa
                    WHERE id = %s AND activo = TRUE
                    LIMIT 1
                    """,
                    [empresa_id],
                )
                row = cursor.fetchone()
            if not row:
                return [
                    ProvisionEmpresaResult(
                        empresa_id=empresa_id,
                        error="Empresa no encontrada o inactiva",
                    )
                ]
            empresa = SuscriptorEmpresa(id=int(row[0]), activo=True)
        except Exception as raw_exc:  # noqa: BLE001
            return [ProvisionEmpresaResult(empresa_id=empresa_id, error=str(raw_exc))]

    if not empresa:
        return [
            ProvisionEmpresaResult(
                empresa_id=empresa_id,
                error="Empresa no encontrada o inactiva",
            )
        ]

    # Obligatorio antes del queryset: sin plantillas no se crean cuentas prefijadas.
    asegurar_plantillas_oceanic_servicio()

    plantillas = (
        User.all_objects.filter(acceso_todas_empresas=True, is_deleted=False)
        .order_by("id")
        .distinct()
    )
    resultados: list[ProvisionEmpresaResult] = []
    for plantilla in plantillas:
        resultados.append(
            _provisionar_usuario_en_empresa(
                plantilla=plantilla,
                empresa=empresa,
                password=None,
            )
        )

    estado = estado_provision_soporte_empresa(empresa_id)
    if not estado["soporte_ok"]:
        logger.warning(
            "Reintentando usuario soporte empresa_id=%s "
            "(default_ok=%s tenant_ok=%s)",
            empresa_id,
            estado["default_ok"],
            estado["tenant_ok"],
        )
        resultados.append(asegurar_usuario_soporte_en_empresa(empresa))
    reparados = _reparar_usuarios_prefijo_sin_empresa(int(empresa_id))
    if reparados:
        logger.info(
            "Reparados %s usuario(s) prefijo %s_* sin empresa_id",
            reparados,
            empresa_id,
        )
    # Bodega en default (login). El espejo tenant empresa_id/bodega_id es paso final.
    bodega_ok = 0
    for u in User.all_objects.filter(
        is_deleted=False,
    ).filter(
        Q(empresa_id=empresa_id)
        | Q(username__startswith=f"{empresa_id}_")
        | Q(email__istartswith=f"{empresa_id}_")
    ):
        try:
            if not getattr(u, "bodega_id", None):
                if _asignar_bodega_preferente(u, int(empresa_id)):
                    bodega_ok += 1
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "No se asignó bodega en default a user %s empresa %s: %s",
                u.username,
                empresa_id,
                exc,
            )
    if bodega_ok:
        logger.info(
            "Bodega asignada en default a %s usuario(s) de empresa %s",
            bodega_ok,
            empresa_id,
        )

    # Paso final: solo si el tenant ya terminó migrate (columnas empresa_id/bodega_id).
    final = finalizar_asignacion_empresa_bodega_usuarios(int(empresa_id))
    if final.get("skipped"):
        logger.info(
            "Paso final empresa/bodega diferido empresa_id=%s reason=%s "
            "(se ejecutará al completar sync del tenant)",
            empresa_id,
            final.get("reason"),
        )
    else:
        logger.info(
            "Paso final empresa/bodega empresa_id=%s tenant_ok=%s/%s",
            empresa_id,
            final.get("tenant_ok"),
            final.get("usuarios"),
        )

    estado_final = estado_provision_soporte_empresa(empresa_id)
    if estado_final["tenant_disponible"]:
        reparo_tenant = False
        role_admin = None
        for correo_base in _emails_plantillas_oceanic_servicio():
            if _usuario_global_oceanic_existe_en_tenant(int(empresa_id), correo_base):
                continue
            username_base = username_base_desde_email(correo_base)
            username_pref, _email_pref = credenciales_prefijadas_por_empresa(
                int(empresa_id), correo_base, username_base
            )
            logger.warning(
                "Reparación final cuenta Oceanic en tenant empresa_id=%s username=%s",
                empresa_id,
                username_pref,
            )
            cuenta = User.all_objects.filter(
                username__iexact=username_pref, is_deleted=False
            ).first()
            if cuenta:
                if role_admin is None:
                    role_admin = _role_administrador()
                _asegurar_usuario_global_en_tenant(
                    cuenta,
                    empresa_id,
                    role_admin,
                    finalizar_bodega=True,
                )
                reparo_tenant = True
        if reparo_tenant:
            finalizar_asignacion_empresa_bodega_usuarios(int(empresa_id))
            estado_final = estado_provision_soporte_empresa(empresa_id)

    if estado_final["soporte_ok"]:
        logger.info(
            "Provision soporte verificado empresa_id=%s username=%s "
            "default_ok=%s tenant_ok=%s",
            empresa_id,
            estado_final["username"],
            estado_final["default_ok"],
            estado_final["tenant_ok"],
        )
    else:
        logger.error(
            "Provision soporte INCOMPLETO empresa_id=%s username=%s "
            "default_ok=%s tenant_ok=%s tenant_disponible=%s",
            empresa_id,
            estado_final["username"],
            estado_final["default_ok"],
            estado_final["tenant_ok"],
            estado_final["tenant_disponible"],
        )

    return resultados


def habilitar_acceso_global(
    *,
    email: str,
    password: str | None = None,
    name: str | None = None,
    first_name: str = "",
    last_name: str = "",
    solo_bd_local: bool = False,
):
    email_base = email_base_desde_valor(email)
    if not email_base or "@" not in email_base:
        raise ValueError("Debe indicar un correo válido (sin prefijo de empresa).")

    username_base = username_base_desde_email(email_base)
    if not username_base:
        raise ValueError("El correo debe tener una parte válida antes del @.")

    plantilla = _upsert_plantilla_global(
        email_base=email_base,
        username_base=username_base,
        password=password,
        name=name,
        first_name=first_name,
        last_name=last_name,
    )

    resultados: list[ProvisionEmpresaResult] = []
    empresas = _empresas_activas_con_bd(solo_bd_local=solo_bd_local)
    for empresa in empresas:
        resultados.append(
            _provisionar_usuario_en_empresa(
                plantilla=plantilla,
                empresa=empresa,
                password=password,
            )
        )

    return plantilla, resultados, empresas


def asegurar_acceso_global_provisionado(user) -> None:
    """
    Si el usuario autenticado tiene acceso global, garantiza su cuenta prefijada
    en la empresa actual (útil tras login o cambio de empresa).
    """
    if not usuario_tiene_acceso_global(user):
        return

    email_base = email_base_desde_valor(getattr(user, "email", "") or "")
    plantilla = obtener_usuario_plantilla_global(email_base)
    if not plantilla:
        return

    empresa_id = getattr(user, "empresa_id", None)
    if not empresa_id:
        return

    empresa = SuscriptorEmpresa.objects.using("default").filter(id=empresa_id).first()
    if not empresa:
        return

    _provisionar_usuario_en_empresa(
        plantilla=plantilla,
        empresa=empresa,
        password=None,
    )
