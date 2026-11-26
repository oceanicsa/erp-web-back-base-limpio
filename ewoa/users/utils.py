"""
Utilidades para el módulo de usuarios.
"""

# pylint: disable=broad-exception-caught,too-many-return-statements
# pylint: disable=too-many-arguments,too-many-locals,too-many-branches
# pylint: disable=too-many-statements,protected-access,unused-variable

import logging
import re

logger = logging.getLogger(__name__)

_BODEGA_PRINCIPAL_PREFIJO = "01"
_BODEGA_PRINCIPAL_DESCRIPCION = "Principal"


def ensure_principal_bodega_in_company_db(db_name: str) -> int | None:
    """
    API pública: garantiza bodega Principal en BD tenant; retorna su id.
    """
    return _ensure_principal_bodega_in_company_db(db_name)


def _bodega_principal_id_en_tenant(db_name: str) -> int | None:
    from ewoa.inventory.models import Bodega

    for prefijo in (_BODEGA_PRINCIPAL_PREFIJO, "PR"):
        existing = (
            Bodega.objects.using(db_name)
            .filter(prefijo=prefijo, activo=True)
            .values_list("id", flat=True)
            .first()
        )
        if existing:
            return int(existing)

    existing = (
        Bodega.objects.using(db_name)
        .filter(descripcion=_BODEGA_PRINCIPAL_DESCRIPCION, activo=True)
        .values_list("id", flat=True)
        .first()
    )
    if existing:
        return int(existing)

    primera = _primera_bodega_activa_en_tenant(db_name)
    if primera:
        return int(primera.pk)
    return None


def _ensure_principal_bodega_in_company_db(db_name: str) -> int | None:
    """
    Garantiza la bodega Principal en la BD empresa; retorna su id.
    """
    from django.db import IntegrityError
    from django.db.utils import ProgrammingError

    from ewoa.inventory.models import Bodega

    try:
        existing_id = _bodega_principal_id_en_tenant(db_name)
        if existing_id:
            return existing_id

        bodega = Bodega(
            descripcion=_BODEGA_PRINCIPAL_DESCRIPCION,
            prefijo=_BODEGA_PRINCIPAL_PREFIJO,
            maneja_existencias=True,
            activo=True,
        )
        try:
            bodega.save(using=db_name)
        except IntegrityError:
            existing_id = _bodega_principal_id_en_tenant(db_name)
            if existing_id:
                return existing_id
            raise
        return int(bodega.pk)
    except ProgrammingError:
        logger.debug(
            "inp_bodega no disponible en %s; "
            "usuario sin bodega hasta terminar migrate.",
            db_name,
        )
        return None


def _primera_bodega_activa_en_tenant(db_name: str):
    from django.db.utils import ProgrammingError

    from ewoa.inventory.models import Bodega

    try:
        return (
            Bodega.objects.using(db_name)
            .filter(activo=True)
            .order_by("prefijo")
            .first()
        )
    except ProgrammingError:
        return None


def asignar_bodega_desde_empresa_tenant(user, empresa_id: int) -> bool:
    """Asigna al usuario (BD default) una bodega existente en la empresa tenant.

    Crea/reutiliza la fila equivalente en default por prefijo para la FK.
    """
    from ewoa.core.services.company_db_resolver import CompanyDbResolver
    from ewoa.inventory.models import Bodega

    try:
        db_alias = CompanyDbResolver.resolve_company_db(int(empresa_id))
    except Exception as exc:  # noqa: BLE001
        logger.debug("No se resolvió BD empresa %s para bodega: %s", empresa_id, exc)
        return False

    tenant_bodega = _primera_bodega_activa_en_tenant(db_alias)
    if tenant_bodega is None:
        tenant_bodega_id = _ensure_principal_bodega_in_company_db(db_alias)
        if not tenant_bodega_id:
            return False
        tenant_bodega = (
            Bodega.objects.using(db_alias).filter(pk=tenant_bodega_id).first()
        )
    if tenant_bodega is None:
        return False

    try:
        default_bodega = Bodega.objects.filter(
            prefijo=tenant_bodega.prefijo, activo=True
        ).first()
        if default_bodega is None:
            from django.db import IntegrityError

            try:
                default_bodega = Bodega(
                    descripcion=tenant_bodega.descripcion,
                    prefijo=tenant_bodega.prefijo,
                    maneja_existencias=getattr(
                        tenant_bodega, "maneja_existencias", True
                    ),
                    activo=True,
                )
                default_bodega.save()
            except IntegrityError:
                default_bodega = (
                    Bodega.objects.filter(
                        prefijo=tenant_bodega.prefijo, activo=True
                    ).first()
                    or Bodega.objects.filter(
                        descripcion=tenant_bodega.descripcion, activo=True
                    ).first()
                )
        if default_bodega is None:
            return False

        if user.bodega_id != default_bodega.id:
            user.bodega = default_bodega
            user.save(update_fields=["bodega_id"])
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "No se pudo asignar bodega en default para empresa %s (user %s): %s",
            empresa_id,
            getattr(user, "username", user.pk),
            exc,
        )
        return False


def _resolve_bodega_id_for_company_db(user, db_name: str) -> int | None:
    """Mapea bodega_id del usuario (BD default/admin) al id equivalente en la BD
    empresa.

    Los ids numéricos no coinciden entre BDs; se resuelve por prefijo.
    """
    from django.conf import settings
    from django.db.utils import ConnectionDoesNotExist, ProgrammingError

    from ewoa.inventory.models import Bodega

    if not db_name or db_name not in settings.DATABASES:
        return None

    try:
        bodega_id = getattr(user, "bodega_id", None)
        if not bodega_id:
            return _ensure_principal_bodega_in_company_db(db_name)

        prefijo = (
            Bodega.objects.filter(pk=bodega_id)
            .values_list("prefijo", flat=True)
            .first()
        )
        if not prefijo:
            return _ensure_principal_bodega_in_company_db(db_name)

        tenant_bodega_id = (
            Bodega.objects.using(db_name)
            .filter(prefijo=prefijo, activo=True)
            .values_list("id", flat=True)
            .first()
        )
        if tenant_bodega_id:
            return int(tenant_bodega_id)

        return _ensure_principal_bodega_in_company_db(db_name)
    except ConnectionDoesNotExist:
        logger.debug(
            "Alias tenant %s no registrado al resolver bodega (empresa).",
            db_name,
        )
        return None
    except ProgrammingError:
        logger.debug(
            "No se pudo resolver bodega en %s (migrate inventory pendiente).",
            db_name,
        )
        return None


def resolve_user_bodega_for_api(user) -> dict | None:
    """Bodega del usuario con id y etiqueta de la BD tenant (cuando aplica).

    Evita exponer PKs de la BD default que no existen en inventory_bodega del tenant.
    """
    from ewoa.inventory.models import Bodega

    empresa_id = getattr(user, "empresa_id", None)
    if empresa_id:
        try:
            bodega = bodega_operativa_en_tenant_para_usuario(user)
            if bodega is not None:
                return {
                    "id": int(bodega.id),
                    "display_name": bodega.display_name,
                    "prefijo": bodega.prefijo,
                }
        except Exception:
            logger.exception(
                "No se pudo resolver bodega tenant para usuario id=%s",
                getattr(user, "pk", None),
            )
            return None

    bodega_id = getattr(user, "bodega_id", None)
    if not bodega_id:
        return None

    bodega = Bodega.objects.filter(pk=bodega_id).first()
    if not bodega:
        return None

    return {
        "id": int(bodega.id),
        "display_name": bodega.display_name,
        "prefijo": bodega.prefijo,
    }


def resolve_tenant_bodega_id_for_user(user) -> int | None:
    """PK de bodega en la BD tenant del usuario (para filtros POS/KDS).

    No usar ``user.bodega_id`` crudo: en login vive en default y el id numérico suele no
    coincidir con ``inventory_bodega`` del tenant.
    """
    bodega_api = resolve_user_bodega_for_api(user)
    if bodega_api and bodega_api.get("id") is not None:
        return int(bodega_api["id"])
    bodega_id = getattr(user, "bodega_id", None)
    if bodega_id is None:
        return None
    try:
        return int(bodega_id)
    except (TypeError, ValueError):
        return None


def bodega_desde_fk_usuario(user):
    """Resuelve users_user.bodega_id sin lanzar DoesNotExist si el id está huérfano.

    ``user.bodega`` explota cuando bodega_id apunta a una fila borrada o desfasada entre
    catálogo y BD tenant; aquí se usa lookup seguro y fallback posterior.
    """
    from ewoa.inventory.models import Bodega

    bodega_id = getattr(user, "bodega_id", None)
    if not bodega_id:
        return None

    db = getattr(getattr(user, "_state", None), "db", None) or "default"
    if db != "default":
        bodega = Bodega.objects.using(db).filter(pk=bodega_id).first()
    else:
        bodega = Bodega.objects.filter(pk=bodega_id).first()

    if bodega is None:
        logger.debug(
            "bodega_id=%s huérfano en BD %s (user id=%s); resolver por prefijo.",
            bodega_id,
            db,
            getattr(user, "pk", None),
        )
    return bodega


def bodega_operativa_en_tenant_para_usuario(user):
    """Instancia de bodega en el tenant para reglas operativas (contabilidad, etc.).

    Prioriza la FK ``users_user.bodega`` del tenant. Si está vacía, resuelve desde el
    catálogo (BD default) por prefijo, igual que la API de usuarios.
    """
    from ewoa.inventory.models import Bodega

    if user is None:
        return None

    bodega = bodega_desde_fk_usuario(user)
    if bodega is not None:
        return bodega

    empresa_id = getattr(user, "empresa_id", None)
    catalog_user = user
    if not getattr(user, "bodega_id", None):
        try:
            from django.contrib.auth import get_user_model

            catalog_row = (
                get_user_model().objects.using("default").filter(pk=user.pk).first()
            )
            if catalog_row is not None:
                catalog_user = catalog_row
                if not empresa_id:
                    empresa_id = catalog_row.empresa_id
        except Exception:
            logger.debug(
                "No se pudo leer usuario %s en catálogo para bodega tenant",
                getattr(user, "pk", None),
                exc_info=True,
            )

    if not empresa_id:
        return None

    from ewoa.core.services.company_db_resolver import resolve_company_db_alias

    db_name = resolve_company_db_alias(int(empresa_id))
    if not db_name:
        return None

    tenant_bodega_id = _resolve_bodega_id_for_company_db(catalog_user, db_name)
    if not tenant_bodega_id:
        return None

    return Bodega.objects.using(db_name).filter(pk=tenant_bodega_id).first()


def _get_company_user_table_columns(db_name: str) -> frozenset[str]:
    """
    Columnas reales de users_user en la BD tenant (puede estar en migrate parcial).
    """
    from django.db import connections

    with connections[db_name].cursor() as cursor:
        cursor.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = 'users_user'
            """
        )
        return frozenset(row[0] for row in cursor.fetchall())


def company_db_table_exists(db_name: str, table_name: str) -> bool:
    """
    Indica si una tabla existe en la BD tenant (útil durante migrate en background).
    """
    from django.db import connections

    try:
        with connections[db_name].cursor() as cursor:
            cursor.execute(
                """
                SELECT 1
                FROM information_schema.tables
                WHERE table_schema = current_schema()
                  AND table_name = %s
                LIMIT 1
                """,
                [table_name],
            )
            return cursor.fetchone() is not None
    except Exception:
        return False


def create_log_acceso_en_tenant_db(
    user,
    *,
    user_agent: str,
    ip_publica: str,
    tipo_acceso: str,
    metodo: str,
    exitoso: bool = True,
) -> bool:
    """Escribe ``log_evento`` en la BD tenant del usuario.

    Tras ``transaction.on_commit`` (login/logout) el router ya no tiene ``current_user``
    y un ``LogAcceso.objects.create()`` iría a ``default`` (admin/ewoa_test), donde no
    existe ``log_evento``.
    """
    from ewoa.core.middleware import set_current_user
    from ewoa.core.services.company_db_resolver import resolve_company_db_alias
    from ewoa.users.models import LogAcceso

    empresa_id = getattr(user, "empresa_id", None)
    if not empresa_id:
        return False
    tenant_db_name = resolve_company_db_alias(int(empresa_id))
    if not tenant_db_name:
        return False
    if not company_db_table_exists(tenant_db_name, "log_evento"):
        return False
    set_current_user(user)
    user_model = type(user)
    from django.conf import settings
    from django.db.utils import ConnectionDoesNotExist

    if tenant_db_name not in settings.DATABASES:
        return False
    try:
        tenant_user = (
            user_model.objects.using(tenant_db_name).filter(pk=user.pk).first()
        )
        if not tenant_user:
            return False
        LogAcceso.objects.using(tenant_db_name).create(
            usuario=tenant_user,
            user_agent=user_agent or "",
            ip_publica=ip_publica or "",
            tipo_acceso=tipo_acceso,
            metodo=metodo,
            exitoso=exitoso,
        )
    except ConnectionDoesNotExist:
        return False
    return True


def company_db_column_exists(db_name: str, table_name: str, column_name: str) -> bool:
    """
    Indica si una columna existe en la BD tenant.
    """
    from django.db import connections

    try:
        with connections[db_name].cursor() as cursor:
            cursor.execute(
                """
                SELECT 1
                FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = %s
                  AND column_name = %s
                LIMIT 1
                """,
                [table_name, column_name],
            )
            return cursor.fetchone() is not None
    except Exception:
        return False


def reset_company_db_connection(db_name: str | None) -> None:
    """
    Cierra la conexión tenant para evitar 'transaction is aborted' en la misma request.
    """
    if not db_name:
        return
    try:
        from django.db import connections

        connections[db_name].close()
    except Exception:
        pass


def reset_default_db_connection() -> None:
    """
    Cierra default tras un error SQL; evita 'current transaction is aborted'.
    """
    try:
        from django.db import connections

        connections["default"].close()
    except Exception:
        pass


def _tenant_user_field_values(user, tenant_bodega_id) -> dict:
    """Campos a replicar en ``users_user`` del tenant.

    ``empresa_id`` y ``bodega_id`` se incluyen cuando el tenant ya tiene esas columnas
    (users.0006+); si no, se filtran al sincronizar.
    """
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "password": user.password,
        "first_name": user.first_name or "",
        "last_name": user.last_name or "",
        "is_staff": user.is_staff,
        "is_active": user.is_active,
        "is_superuser": user.is_superuser,
        "date_joined": user.date_joined,
        "name": getattr(user, "name", "") or "",
        "logo": getattr(user, "logo", None),
        # En sync temprano van None; el paso final las escribe.
        "empresa_id": None,
        "bodega_id": tenant_bodega_id,
        "last_login": user.last_login,
        "es_vendedor": getattr(user, "es_vendedor", False),
        "codigo_vendedor": getattr(user, "codigo_vendedor", "") or "",
        "mostrar_lista_descuentos": getattr(user, "mostrar_lista_descuentos", False),
        "solo_tipos_factura_venta_compra": getattr(
            user, "solo_tipos_factura_venta_compra", False
        ),
        "limitar_borrar_productos_facturas": getattr(
            user, "limitar_borrar_productos_facturas", False
        ),
        "prohibir_descuentos_movimientos": getattr(
            user, "prohibir_descuentos_movimientos", False
        ),
        "is_deleted": getattr(user, "is_deleted", False),
        "acceso_todas_empresas": getattr(user, "acceso_todas_empresas", False),
    }


def _empresa_row_exists_in_company_db(db_name: str, empresa_id: int) -> bool:
    """
    True si ``core_suscriptorempresa`` ya tiene la fila (FK usable).
    """
    from django.db import connections
    from django.db.utils import ProgrammingError

    if not empresa_id:
        return False
    try:
        with connections[db_name].cursor() as cursor:
            cursor.execute(
                """
                SELECT 1
                FROM information_schema.tables
                WHERE table_schema = current_schema()
                  AND table_name = 'core_suscriptorempresa'
                LIMIT 1
                """
            )
            if not cursor.fetchone():
                return False
            cursor.execute(
                "SELECT 1 FROM core_suscriptorempresa WHERE id = %s LIMIT 1",
                [empresa_id],
            )
            return cursor.fetchone() is not None
    except ProgrammingError:
        return False
    except Exception:
        return False


def _pg_disable_fk_checks(cursor) -> None:
    """
    Permite INSERT/UPDATE ignorando FKs (sesión actual).
    """
    try:
        cursor.execute("SET session_replication_role = replica")
    except Exception as exc:  # noqa: BLE001
        msg = str(exc).lower()
        if "session_replication_role" in msg or "permission denied" in msg:
            raise
        raise


def _pg_enable_fk_checks(cursor) -> None:
    try:
        cursor.execute("SET session_replication_role = DEFAULT")
    except Exception:  # noqa: BLE001
        pass


def _nit_para_espejo_tenant(
    nit: str | None, empresa_id: int, *, alt: bool = False
) -> str:
    """
    core_suscriptorempresa.nit es varchar(12) en tenant; normaliza desde admin.
    """
    if alt:
        return f"E{int(empresa_id)}"[:12]
    base = (nit or "").strip().upper()
    base = re.sub(r"[.\s]", "", base)
    base = re.sub(r"-\d$", "", base)
    base = base.replace("-", "")
    return base[:12]


def _tenant_has_column(cursor, table: str, column: str) -> bool:
    cursor.execute(
        """
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = %s
          AND column_name = %s
        LIMIT 1
        """,
        [table, column],
    )
    return cursor.fetchone() is not None


_TENANT_MIRROR_FK_COLS = (
    ("regimen_id", "ttp_regimen_fiscal"),
    ("ciudad_id", "ttp_ciudad"),
    ("actividad_economica_id", "ttp_actividad_economica"),
)


def _sanitize_empresa_mirror_extra_for_tenant(
    cursor, extra: dict, empresa=None
) -> dict:
    """Espejo mínimo para FK ``users_user.empresa_id``.

    Catálogo DIAN en default puede tener ids distintos al tenant: se remapea por
    codigo_dane / codigo / descripcion antes de anular la FK.
    """
    sanitized = dict(extra)
    if empresa is not None:
        sanitized = _remap_empresa_mirror_fks_for_tenant(cursor, sanitized, empresa)

    for col, table in _TENANT_MIRROR_FK_COLS:
        pk = sanitized.get(col)
        if pk is None:
            continue
        try:
            cursor.execute(
                f"SELECT 1 FROM {table} WHERE id = %s LIMIT 1",
                [int(pk)],
            )
            if not cursor.fetchone():
                sanitized[col] = None
        except Exception:  # noqa: BLE001
            sanitized[col] = None
    return sanitized


def _catalog_fk_match_value(table: str, pk, column: str):
    """
    Lee una columna de catálogo (default) sin ORM Ciudad/Región (ttp_ciudad legacy).
    """
    if pk is None:
        return None
    from django.db import connections
    from django.db.utils import ProgrammingError

    try:
        with connections["default"].cursor() as cat:
            cat.execute(
                f"SELECT {column} FROM {table} WHERE id = %s LIMIT 1",
                [int(pk)],
            )
            row = cat.fetchone()
            return row[0] if row else None
    except (ProgrammingError, ValueError, TypeError):
        return None


def _remap_empresa_mirror_fks_for_tenant(cursor, extra: dict, empresa) -> dict:
    """
    Traduce ids de catálogo admin → ids homólogos en el tenant.
    """
    out = dict(extra)
    ciudad_pk = out.get("ciudad_id")
    if empresa is not None and ciudad_pk is None:
        ciudad_pk = getattr(empresa, "ciudad_id", None)
    dane = _catalog_fk_match_value("ttp_ciudad", ciudad_pk, "codigo_dane")
    if dane is not None:
        tid = _tenant_catalog_id_by_field(
            cursor, "ttp_ciudad", "codigo_dane", dane, out.get("ciudad_id")
        )
        if tid is not None:
            out["ciudad_id"] = tid

    regimen_pk = out.get("regimen_id")
    if empresa is not None and regimen_pk is None:
        regimen_pk = getattr(empresa, "regimen_id", None)
    desc = _catalog_fk_match_value("ttp_regimen_fiscal", regimen_pk, "descripcion")
    if desc is not None:
        tid = _tenant_catalog_id_by_field(
            cursor,
            "ttp_regimen_fiscal",
            "descripcion",
            desc,
            out.get("regimen_id"),
        )
        if tid is not None:
            out["regimen_id"] = tid

    act_pk = out.get("actividad_economica_id")
    if empresa is not None and act_pk is None:
        act_pk = getattr(empresa, "actividad_economica_id", None)
    cod = _catalog_fk_match_value("ttp_actividad_economica", act_pk, "codigo")
    if cod is not None:
        tid = _tenant_catalog_id_by_field(
            cursor,
            "ttp_actividad_economica",
            "codigo",
            cod,
            out.get("actividad_economica_id"),
        )
        if tid is not None:
            out["actividad_economica_id"] = tid

    return out


def _tenant_catalog_id_by_field(
    cursor,
    table: str,
    match_column: str,
    match_value,
    catalog_pk,
) -> int | None:
    if catalog_pk is not None:
        try:
            cursor.execute(
                f"SELECT 1 FROM {table} WHERE id = %s LIMIT 1",
                [int(catalog_pk)],
            )
            if cursor.fetchone():
                return int(catalog_pk)
        except Exception:  # noqa: BLE001
            pass
    if match_value is None or str(match_value).strip() == "":
        return None
    try:
        cursor.execute(
            f"SELECT id FROM {table} WHERE {match_column} = %s LIMIT 1",
            [str(match_value).strip()],
        )
        row = cursor.fetchone()
        return int(row[0]) if row else None
    except Exception:  # noqa: BLE001
        return None


def _suscriptor_mirror_insert_sql(cursor, suscriptor_params_base, extra=None):
    """INSERT core_suscriptor según columnas del tenant (p.

    ej. demo_activo NOT NULL).
    """
    extra = extra or {}
    cols = [
        "id",
        "subdominio",
        "bd_host",
        "bd_schema",
        "bd_password_user",
        "bd_port",
        "bd_user_name",
        "identificacion",
        "nombre",
        "telefono",
        "email",
        "direccion",
        "estado",
    ]
    vals = list(suscriptor_params_base)
    for col, default in (
        ("demo_activo", False),
        ("demo_fecha_inicio", None),
        ("demo_fecha_fin", None),
    ):
        if _tenant_has_column(cursor, "core_suscriptor", col):
            cols.append(col)
            vals.append(extra.get(col, default))
    placeholders = ", ".join(["%s"] * len(vals))
    sql = f"""
        INSERT INTO core_suscriptor ({", ".join(cols)})
        VALUES ({placeholders})
        ON CONFLICT (id) DO NOTHING
    """
    return sql, vals


def _empresa_mirror_extra_from_orm(empresa) -> dict:
    """
    Valores opcionales de SuscriptorEmpresa para columnas extra del tenant.
    """
    if empresa is None:
        return {}
    return {
        "tipo_persona": getattr(empresa, "tipo_persona", None) or "NATURAL",
        "es_agente_retenedor": bool(getattr(empresa, "es_agente_retenedor", True)),
        "es_exenta_retencion": bool(getattr(empresa, "es_exenta_retencion", False)),
        "practicar_retencion_regimen_simple": bool(
            getattr(empresa, "practicar_retencion_regimen_simple", False)
        ),
        "ciudad_id": getattr(empresa, "ciudad_id", None),
        "regimen_id": getattr(empresa, "regimen_id", None),
        "actividad_economica_id": getattr(empresa, "actividad_economica_id", None),
        "fecha_registro": getattr(empresa, "fecha_registro", None),
        "logo_empresa": getattr(empresa, "logo_empresa", None),
        "ia_consultas_activo": bool(getattr(empresa, "ia_consultas_activo", False)),
        "ia_limite_consultas_mensual": getattr(
            empresa, "ia_limite_consultas_mensual", None
        ),
        "ia_consultas_vigencia_hasta": getattr(
            empresa, "ia_consultas_vigencia_hasta", None
        ),
        "whatsapp_envios_activo": bool(
            getattr(empresa, "whatsapp_envios_activo", True)
        ),
        "whatsapp_limite_envios_mensual": getattr(
            empresa, "whatsapp_limite_envios_mensual", None
        ),
        "dian_consultas_activo": bool(getattr(empresa, "dian_consultas_activo", True)),
        "dian_limite_consultas_mensual": getattr(
            empresa, "dian_limite_consultas_mensual", None
        ),
        "correo_fc_buzon_activo": bool(
            getattr(empresa, "correo_fc_buzon_activo", False)
        ),
        "agenda_recordatorios_cron_activo": bool(
            getattr(empresa, "agenda_recordatorios_cron_activo", False)
        ),
        "estado_provisionamiento": (
            getattr(empresa, "estado_provisionamiento", None) or "ready"
        ),
        "provisionamiento_paso": (
            getattr(empresa, "provisionamiento_paso", None) or "done"
        ),
        "provisionamiento_iniciado_en": getattr(
            empresa, "provisionamiento_iniciado_en", None
        ),
        "provisionamiento_finalizado_en": getattr(
            empresa, "provisionamiento_finalizado_en", None
        ),
        "provisionamiento_error": getattr(empresa, "provisionamiento_error", None),
        "integraciones_conexiones_programadas_activo": bool(
            getattr(empresa, "integraciones_conexiones_programadas_activo", False)
        ),
    }


def _empresa_mirror_insert_sql(
    cursor, emp_base, empresa_id, empresa_extra=None, empresa=None
):
    """
    INSERT core_suscriptorempresa según columnas del tenant.
    """
    extra = _sanitize_empresa_mirror_extra_for_tenant(
        cursor, empresa_extra or {}, empresa
    )
    cols = [
        "id",
        "suscriptor_id",
        "es_empresa_principal",
        "nit",
        "razon_social",
        "telefono",
        "email",
        "direccion",
        "activo",
        "bd_host",
        "bd_schema",
        "bd_port",
    ]
    vals = list(emp_base)
    vals[3] = _nit_para_espejo_tenant(vals[3], int(empresa_id))
    if len(vals) > 11 and vals[11] is not None:
        vals[11] = str(vals[11])
    for col, default in (
        ("tipo_persona", "NATURAL"),
        ("es_agente_retenedor", True),
        ("es_exenta_retencion", False),
        ("practicar_retencion_regimen_simple", False),
        ("ciudad_id", None),
        ("regimen_id", None),
        ("actividad_economica_id", None),
        ("fecha_registro", None),
        ("logo_empresa", None),
        ("ia_consultas_activo", False),
        ("ia_limite_consultas_mensual", None),
        ("ia_consultas_vigencia_hasta", None),
        ("whatsapp_envios_activo", True),
        ("whatsapp_limite_envios_mensual", None),
        ("dian_consultas_activo", True),
        ("dian_limite_consultas_mensual", None),
        ("correo_fc_buzon_activo", False),
        ("agenda_recordatorios_cron_activo", False),
        ("estado_provisionamiento", "ready"),
        ("provisionamiento_paso", "done"),
        ("provisionamiento_iniciado_en", None),
        ("provisionamiento_finalizado_en", None),
        ("provisionamiento_error", None),
        ("integraciones_conexiones_programadas_activo", False),
    ):
        if _tenant_has_column(cursor, "core_suscriptorempresa", col):
            cols.append(col)
            vals.append(extra.get(col, default))
    placeholders = ", ".join(["%s"] * len(vals))
    sql = f"""
        INSERT INTO core_suscriptorempresa ({", ".join(cols)})
        VALUES ({placeholders})
        ON CONFLICT (id) DO NOTHING
    """
    return sql, vals


def _empresa_mirror_update_sql(
    cursor, emp_base, empresa_id, empresa_extra=None, empresa=None
):
    """
    UPDATE espejo tenant desde catálogo (datos comerciales + FKs remapeadas).
    """
    extra = _sanitize_empresa_mirror_extra_for_tenant(
        cursor, empresa_extra or {}, empresa
    )
    set_clauses: list[str] = []
    params: list = []
    for col, idx, transform in (
        ("nit", 3, lambda v: _nit_para_espejo_tenant(v, int(empresa_id))),
        ("razon_social", 4, None),
        ("telefono", 5, None),
        ("email", 6, None),
        ("direccion", 7, None),
        ("activo", 8, None),
    ):
        if _tenant_has_column(cursor, "core_suscriptorempresa", col):
            val = emp_base[idx]
            if transform is not None:
                val = transform(val)
            set_clauses.append(f"{col} = %s")
            params.append(val)
    for col, default in (
        ("tipo_persona", "NATURAL"),
        ("es_agente_retenedor", True),
        ("es_exenta_retencion", False),
        ("practicar_retencion_regimen_simple", False),
        ("ciudad_id", None),
        ("regimen_id", None),
        ("actividad_economica_id", None),
        ("fecha_registro", None),
        ("logo_empresa", None),
        ("ia_consultas_activo", False),
        ("ia_limite_consultas_mensual", None),
        ("ia_consultas_vigencia_hasta", None),
        ("whatsapp_envios_activo", True),
        ("whatsapp_limite_envios_mensual", None),
        ("dian_consultas_activo", True),
        ("dian_limite_consultas_mensual", None),
        ("correo_fc_buzon_activo", False),
        ("agenda_recordatorios_cron_activo", False),
        ("integraciones_conexiones_programadas_activo", False),
        ("estado_provisionamiento", "ready"),
        ("provisionamiento_paso", "done"),
        ("provisionamiento_iniciado_en", None),
        ("provisionamiento_finalizado_en", None),
        ("provisionamiento_error", None),
    ):
        if _tenant_has_column(cursor, "core_suscriptorempresa", col):
            set_clauses.append(f"{col} = %s")
            params.append(extra.get(col, default))
    if not set_clauses:
        return None, None
    params.append(int(empresa_id))
    sql = f"UPDATE core_suscriptorempresa SET {', '.join(set_clauses)} " "WHERE id = %s"
    return sql, tuple(params)


def sync_suscriptorempresa_mirror_to_tenant(db_name: str, empresa_id: int) -> bool:
    """Alinea ``core_suscriptorempresa`` del tenant con el catálogo default.

    INSERT si falta la fila; UPDATE de datos comerciales si ya existe.
    """
    from django.db import connections
    from django.db.utils import ProgrammingError

    from ewoa.core.models.suscriptor import SuscriptorEmpresa

    if not empresa_id:
        return False
    if not _empresa_row_exists_in_company_db(db_name, empresa_id):
        return _ensure_empresa_row_in_company_db(db_name, empresa_id)

    try:
        with connections["default"].cursor() as cursor:
            cursor.execute(
                """
                SELECT nit, razon_social, COALESCE(telefono, ''), email,
                       COALESCE(direccion, ''), activo
                FROM core_suscriptorempresa
                WHERE id = %s
                LIMIT 1
                """,
                [empresa_id],
            )
            row = cursor.fetchone()
        if not row:
            return False

        emp_base = [None] * 12
        emp_base[3:9] = row
        empresa_obj = (
            SuscriptorEmpresa.objects.using("default").filter(pk=empresa_id).first()
        )
        empresa_extra = _empresa_mirror_extra_from_orm(empresa_obj)

        with connections[db_name].cursor() as cursor:
            upd_sql, upd_params = _empresa_mirror_update_sql(
                cursor,
                emp_base,
                int(empresa_id),
                empresa_extra,
                empresa_obj,
            )
            if upd_sql:
                cursor.execute(upd_sql, upd_params)
        return True
    except ProgrammingError as exc:
        reset_company_db_connection(db_name)
        logger.warning(
            "Sync espejo SuscriptorEmpresa id=%s en %s falló (schema): %s",
            empresa_id,
            db_name,
            exc,
        )
        return False
    except Exception as exc:  # noqa: BLE001
        reset_company_db_connection(db_name)
        logger.warning(
            "Sync espejo SuscriptorEmpresa id=%s en %s falló: %s",
            empresa_id,
            db_name,
            exc,
        )
        return False


def _mirror_suscriptor_empresa_rows_in_tenant(
    db_name: str,
    *,
    empresa_id: int,
    suscriptor_id: int,
    need_suscriptor: bool,
    empresa_params_base: list,
    empresa_extra: dict,
    nit: str,
    email: str,
    subdominio: str,
    s_identificacion: str,
    s_email: str,
    suscriptor_sql: str,
    suscriptor_insert_params: list,
    empresa=None,
) -> None:
    """INSERT idempotente en tenant (savepoints + valores alternativos).

    Compatible RDS: no usa ``session_replication_role``.
    """
    from django.db import connections, transaction
    from django.db.utils import IntegrityError

    effective_emp_base = list(empresa_params_base)

    with transaction.atomic(using=db_name):
        with connections[db_name].cursor() as cursor:
            if need_suscriptor and suscriptor_sql:
                cursor.execute("SAVEPOINT sp_mirror_suscriptor")
                try:
                    cursor.execute(suscriptor_sql, suscriptor_insert_params)
                except IntegrityError:
                    cursor.execute("ROLLBACK TO SAVEPOINT sp_mirror_suscriptor")
                    alt = list(suscriptor_insert_params)
                    alt[1] = f"{subdominio}_{suscriptor_id}"[:250]
                    alt[7] = f"{s_identificacion}_{suscriptor_id}"[:50]
                    alt[10] = f"t{suscriptor_id}_{s_email}"[:100]
                    try:
                        cursor.execute(suscriptor_sql, alt)
                    except IntegrityError:
                        cursor.execute("ROLLBACK TO SAVEPOINT sp_mirror_suscriptor")
                        cursor.execute(
                            "SELECT id FROM core_suscriptor ORDER BY id LIMIT 1"
                        )
                        row_s = cursor.fetchone()
                        if not row_s:
                            raise
                        effective_emp_base[1] = int(row_s[0])

            empresa_sql, empresa_params = _empresa_mirror_insert_sql(
                cursor, effective_emp_base, int(empresa_id), empresa_extra, empresa
            )
            cursor.execute("SAVEPOINT sp_mirror_empresa")
            try:
                cursor.execute(empresa_sql, empresa_params)
            except IntegrityError:
                cursor.execute("ROLLBACK TO SAVEPOINT sp_mirror_empresa")
                alt_e = list(effective_emp_base)
                alt_e[3] = _nit_para_espejo_tenant(nit, int(empresa_id), alt=True)
                alt_e[6] = (
                    f"t{empresa_id}_{email}"[:100] if email else f"t{empresa_id}@local"
                )
                empresa_sql, empresa_params = _empresa_mirror_insert_sql(
                    cursor, alt_e, int(empresa_id), empresa_extra, empresa
                )
                cursor.execute(empresa_sql, empresa_params)


def _ensure_empresa_row_in_company_db(db_name: str, empresa_id: int) -> bool:
    """Garantiza ``core_suscriptorempresa`` en tenant para el FK de users_user.

    Copia suscriptor + empresa desde default. Choques unique: valores alternativos
    (savepoints), sin depender de permisos RDS en ``session_replication_role``.
    """
    from django.db import connections
    from django.db.utils import ProgrammingError

    from ewoa.core.models.suscriptor import SuscriptorEmpresa

    if not empresa_id:
        return False
    if _empresa_row_exists_in_company_db(db_name, empresa_id):
        return True

    try:
        with connections["default"].cursor() as cursor:
            cursor.execute(
                """
                SELECT e.id, e.suscriptor_id, e.es_empresa_principal, e.nit,
                       e.razon_social, COALESCE(e.telefono, ''), e.email,
                       COALESCE(e.direccion, ''), e.activo, e.bd_host,
                       e.bd_schema, e.bd_port,
                       s.subdominio, s.bd_host, s.bd_schema, s.bd_password_user,
                       s.bd_port, s.bd_user_name, s.identificacion, s.nombre,
                       COALESCE(s.telefono, ''), s.email, COALESCE(s.direccion, ''),
                       COALESCE(s.demo_activo, FALSE), s.demo_fecha_inicio,
                       s.demo_fecha_fin
                FROM core_suscriptorempresa e
                JOIN core_suscriptor s ON s.id = e.suscriptor_id
                WHERE e.id = %s
                LIMIT 1
                """,
                [empresa_id],
            )
            row = cursor.fetchone()
        if not row:
            logger.warning(
                "SuscriptorEmpresa id=%s no existe en default; no se puede espejar",
                empresa_id,
            )
            return False

        (
            eid,
            suscriptor_id,
            es_principal,
            nit,
            razon_social,
            telefono,
            email,
            direccion,
            activo,
            bd_host,
            bd_schema,
            bd_port,
            subdominio,
            s_bd_host,
            s_bd_schema,
            s_bd_password,
            s_bd_port,
            s_bd_user,
            s_identificacion,
            s_nombre,
            s_telefono,
            s_email,
            s_direccion,
            s_demo_activo,
            s_demo_fecha_inicio,
            s_demo_fecha_fin,
        ) = row

        suscriptor_extra = {
            "demo_activo": bool(s_demo_activo),
            "demo_fecha_inicio": s_demo_fecha_inicio,
            "demo_fecha_fin": s_demo_fecha_fin,
        }
        empresa_obj = (
            SuscriptorEmpresa.objects.using("default").filter(pk=empresa_id).first()
        )
        empresa_extra = _empresa_mirror_extra_from_orm(empresa_obj)

        suscriptor_params = [
            suscriptor_id,
            subdominio,
            s_bd_host,
            s_bd_schema,
            s_bd_password or "n/a",
            s_bd_port,
            s_bd_user,
            s_identificacion,
            s_nombre,
            s_telefono,
            s_email,
            s_direccion,
            0,
        ]
        empresa_params_base = [
            eid,
            suscriptor_id,
            es_principal if es_principal is not None else True,
            nit,
            razon_social,
            telefono,
            email,
            direccion,
            activo if activo is not None else True,
            bd_host,
            bd_schema,
            bd_port,
        ]

        with connections[db_name].cursor() as cursor:
            cursor.execute(
                """
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = current_schema()
                  AND table_name = 'core_suscriptor'
                LIMIT 1
                """
            )
            has_suscriptor = cursor.fetchone() is not None
            if has_suscriptor:
                cursor.execute(
                    "SELECT 1 FROM core_suscriptor WHERE id = %s LIMIT 1",
                    [suscriptor_id],
                )
                need_suscriptor = cursor.fetchone() is None
                suscriptor_sql, suscriptor_insert_params = (
                    _suscriptor_mirror_insert_sql(
                        cursor, suscriptor_params, suscriptor_extra
                    )
                )
            else:
                need_suscriptor = False
                suscriptor_sql = ""
                suscriptor_insert_params = []

        try:
            _mirror_suscriptor_empresa_rows_in_tenant(
                db_name,
                empresa_id=int(eid),
                suscriptor_id=int(suscriptor_id),
                need_suscriptor=need_suscriptor,
                empresa_params_base=empresa_params_base,
                empresa_extra=empresa_extra,
                nit=nit,
                email=email,
                subdominio=subdominio,
                s_identificacion=s_identificacion,
                s_email=s_email,
                suscriptor_sql=suscriptor_sql,
                suscriptor_insert_params=suscriptor_insert_params,
                empresa=empresa_obj,
            )
        except Exception as exc:  # noqa: BLE001
            reset_company_db_connection(db_name)
            logger.warning(
                "No se pudo insertar espejo SuscriptorEmpresa id=%s en %s: %s",
                empresa_id,
                db_name,
                exc,
            )

        ok = _empresa_row_exists_in_company_db(db_name, empresa_id)
        if not ok:
            logger.warning(
                "Tras ensure, SuscriptorEmpresa id=%s sigue ausente en %s",
                empresa_id,
                db_name,
            )
        return ok
    except ProgrammingError as exc:
        reset_company_db_connection(db_name)
        logger.warning(
            "SuscriptorEmpresa id=%s aún no asegurable en %s (migrate pendiente): %s",
            empresa_id,
            db_name,
            exc,
        )
        return False
    except Exception as exc:  # noqa: BLE001
        reset_company_db_connection(db_name)
        logger.warning(
            "No se pudo asegurar SuscriptorEmpresa id=%s en tenant %s: %s",
            empresa_id,
            db_name,
            exc,
        )
        return False


def _update_user_empresa_bodega_raw(
    db_name: str,
    *,
    user_id: int | None = None,
    username_prefix: str | None = None,
    empresa_id: int,
    bodega_id: int | None,
) -> int:
    """UPDATE masivo/directo de empresa_id + bodega_id.

    Si falla por FK, asegura espejo SuscriptorEmpresa y reintenta una vez. Retorna filas
    afectadas.
    """
    from django.db import connections
    from django.db.utils import IntegrityError, ProgrammingError

    available = _get_company_user_table_columns(db_name)
    if "empresa_id" not in available:
        return 0

    sets = ["empresa_id = %s"]
    set_params: list = [int(empresa_id)]
    if bodega_id is not None and "bodega_id" in available:
        sets.append("bodega_id = %s")
        set_params.append(int(bodega_id))

    where_parts: list[str] = []
    where_params: list = []
    if user_id is not None:
        where_parts.append("id = %s")
        where_params.append(int(user_id))
    if username_prefix:
        where_parts.append("(username LIKE %s OR email ILIKE %s)")
        like = f"{username_prefix}_%"
        where_params.extend([like, like])

    if not where_parts:
        return 0

    sql = (
        f"UPDATE users_user SET {', '.join(sets)} " f"WHERE {' OR '.join(where_parts)}"
    )
    params = [*set_params, *where_params]

    def _execute() -> int:
        with connections[db_name].cursor() as cursor:
            cursor.execute(sql, params)
            return cursor.rowcount or 0

    try:
        try:
            return _execute()
        except IntegrityError:
            reset_company_db_connection(db_name)
            _ensure_empresa_row_in_company_db(db_name, int(empresa_id))
            return _execute()
    except ProgrammingError:
        reset_company_db_connection(db_name)
        return 0
    except Exception as exc:  # noqa: BLE001
        reset_company_db_connection(db_name)
        logger.warning(
            "UPDATE raw empresa/bodega falló en %s: %s",
            db_name,
            exc,
        )
        return 0


def forzar_empresa_bodega_usuario_en_tenant(
    user, *, empresa_id: int | None = None, bodega_id: int | None = None
) -> bool:
    """UPDATE directo en tenant: ``empresa_id`` + ``bodega_id`` del usuario.

    Siempre intenta escribir ambos. Si falta la fila FK de SuscriptorEmpresa, la crea en
    tenant (espejo desde default) antes del UPDATE.
    """
    from ewoa.core.services.company_db_resolver import get_company_db_name

    eid = empresa_id if empresa_id is not None else getattr(user, "empresa_id", None)
    if not eid:
        return False
    db_name = None
    try:
        db_name = get_company_db_name(int(eid))
        if not db_name or not company_db_table_exists(db_name, "users_user"):
            return False

        # Conexión fresca: migrate en background puede haber añadido columnas.
        reset_company_db_connection(db_name)

        available = _get_company_user_table_columns(db_name)
        has_empresa_col = "empresa_id" in available
        has_bodega_col = "bodega_id" in available
        if not has_empresa_col and not has_bodega_col:
            logger.debug(
                "Omitiendo forzar empresa/bodega en %s: columnas aún no migradas",
                db_name,
            )
            return False

        if has_empresa_col:
            if not _ensure_empresa_row_in_company_db(db_name, int(eid)):
                logger.warning(
                    "SuscriptorEmpresa id=%s no espejada en %s; "
                    "se intentará UPDATE empresa_id igual",
                    eid,
                    db_name,
                )

        tenant_bodega = None
        if has_bodega_col:
            tenant_bodega = bodega_id
            if tenant_bodega is None:
                tenant_bodega = _resolve_bodega_id_for_company_db(user, db_name)
            if tenant_bodega is None:
                tenant_bodega = _ensure_principal_bodega_in_company_db(db_name)

        if not has_empresa_col:
            # Solo bodega
            if tenant_bodega is None:
                return False
            from django.db import connections

            with connections[db_name].cursor() as cursor:
                cursor.execute(
                    "UPDATE users_user SET bodega_id = %s WHERE id = %s",
                    [int(tenant_bodega), user.id],
                )
            return True

        updated = _update_user_empresa_bodega_raw(
            db_name,
            user_id=int(user.id),
            empresa_id=int(eid),
            bodega_id=int(tenant_bodega) if tenant_bodega is not None else None,
        )
        if updated:
            return True
        # Fallback por prefijo (por si el id en tenant no coincide)
        prefix = str(int(eid))
        updated = _update_user_empresa_bodega_raw(
            db_name,
            username_prefix=prefix,
            empresa_id=int(eid),
            bodega_id=int(tenant_bodega) if tenant_bodega is not None else None,
        )
        return updated > 0
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        if "does not exist" in msg or "UndefinedColumn" in msg:
            logger.debug(
                "Forzar empresa/bodega omitido (schema incompleto) user=%s: %s",
                getattr(user, "username", getattr(user, "pk", None)),
                exc,
            )
        else:
            logger.warning(
                "No se pudo forzar empresa/bodega en tenant para user %s: %s",
                getattr(user, "username", getattr(user, "pk", None)),
                exc,
            )
        reset_company_db_connection(db_name)
        return False


def _defaults_sync_tenant_user(
    field_values: dict, available_columns: frozenset[str] | None = None
) -> dict:
    """Prepara defaults para update_or_create/raw.

    - No escribe ``bodega_id=NULL``.
    - Omite ``empresa_id``/``bodega_id`` si la columna no existe en el tenant.
    - Omite ``empresa_id`` si el valor es None o la fila FK no es usable.
    """
    defaults = {key: value for key, value in field_values.items() if key != "id"}
    if defaults.get("bodega_id") is None:
        defaults.pop("bodega_id", None)
    if defaults.get("empresa_id") is None:
        defaults.pop("empresa_id", None)
    if available_columns is not None:
        defaults = {k: v for k, v in defaults.items() if k in available_columns}
    return defaults


def _sync_user_to_company_db_raw(
    db_name: str, field_values: dict, available_columns: frozenset[str]
) -> None:
    """
    Upsert SQL cuando el ORM no puede leer users_user (migrate tenant pendiente).
    """
    from django.db import connections, transaction

    user_id = field_values["id"]
    writable = {
        key: value
        for key, value in field_values.items()
        if key in available_columns and key != "id"
    }
    if not writable:
        return

    try:
        with transaction.atomic(using=db_name):
            with connections[db_name].cursor() as cursor:
                cursor.execute(
                    "SELECT id FROM users_user WHERE id = %s LIMIT 1",
                    [user_id],
                )
                exists = cursor.fetchone() is not None
                if exists:
                    set_clause = ", ".join(f"{column} = %s" for column in writable)
                    cursor.execute(
                        f"UPDATE users_user SET {set_clause} WHERE id = %s",
                        [*writable.values(), user_id],
                    )
                else:
                    insert_columns = ["id", *writable.keys()]
                    placeholders = ", ".join(["%s"] * len(insert_columns))
                    columns_sql = ", ".join(insert_columns)
                    cursor.execute(
                        f"INSERT INTO users_user ({columns_sql}) "
                        f"VALUES ({placeholders})",
                        [user_id, *writable.values()],
                    )
    except Exception:
        reset_company_db_connection(db_name)
        raise


def _user_model_columns_missing_in_tenant(
    available_columns: frozenset[str],
) -> frozenset[str]:
    from ewoa.users.models import User

    model_columns = {
        field.column for field in User._meta.local_concrete_fields if field.column
    }
    return model_columns - available_columns


def sync_user_to_company_db(user, *, finalizar_empresa_bodega: bool = False):
    """Crea o actualiza una copia del usuario en la BD de la empresa para que LogAcceso,
    audit_logentry, favoritos, etc. puedan referenciarlo por FK. El usuario en default
    se usa solo para login; en la BD de la empresa debe existir la misma fila (mismo id)
    para los logs y eventos.

    ``finalizar_empresa_bodega=True`` solo en el paso final post-provision: escribe
    ``empresa_id`` y ``bodega_id`` en el tenant. En login/sync temprano se omiten (el
    schema puede estar a medias).

    Si existe en la empresa un usuario con el mismo username marcado is_deleted=True
    (ej. se eliminó "holamundo" y se vuelve a crear), se reutiliza esa fila: se
    actualiza a is_deleted=False, id=nuevo_id y los datos del nuevo usuario, y se
    actualizan las FK (log_evento, audit_logentry) al nuevo id.
    """
    # Asegurar que empresa está cargada (p. ej. tras create_user recién creado)
    if getattr(user, "empresa_id", None) and not user.empresa:
        try:
            from django.db import transaction

            with transaction.atomic(using="default"):
                user.refresh_from_db(fields=["empresa"])
        except Exception:
            pass
    if not getattr(user, "empresa_id", None) or not user.empresa:
        return
    db_name = None
    try:
        from django.conf import settings
        from django.db import connections

        from ewoa.core.services.company_db_resolver import resolve_company_db_alias
        from ewoa.users.models import User

        db_name = resolve_company_db_alias(user.empresa.id)
        if not db_name or db_name not in settings.DATABASES:
            return

        if not company_db_table_exists(db_name, "users_user"):
            logger.debug(
                "Omitiendo sync usuario %s: users_user aún no existe en %s",
                user.username,
                db_name,
            )
            return

        conn = connections[db_name]
        with conn.cursor() as cursor:
            # ¿Existe en la empresa una fila eliminada que podamos reutilizar?
            # Priorizar por id, luego por email y finalmente por username.
            cursor.execute(
                """
                SELECT id FROM users_user
                WHERE id = %s AND is_deleted = true
                LIMIT 1
                """,
                [user.id],
            )
            row = cursor.fetchone()
            if not row:
                cursor.execute(
                    """
                SELECT id FROM users_user
                WHERE email = %s AND is_deleted = true
                LIMIT 1
                """,
                    [user.email],
                )
                row = cursor.fetchone()
            if not row:
                cursor.execute(
                    """
                SELECT id FROM users_user
                WHERE username = %s AND is_deleted = true
                LIMIT 1
                """,
                    [user.username],
                )
                row = cursor.fetchone()

        if row:
            old_id = row[0]
            _reuse_deleted_user_row_in_company_db(
                db_name=db_name,
                old_id=old_id,
                new_user=user,
            )
            logger.info(
                "Usuario %s (id=%s) reutilizó fila eliminada (old_id=%s) en BD %s",
                user.username,
                user.id,
                old_id,
                db_name,
            )
            return

        available_columns = _get_company_user_table_columns(db_name)
        tenant_bodega_id = None
        if finalizar_empresa_bodega and "bodega_id" in available_columns:
            tenant_bodega_id = _resolve_bodega_id_for_company_db(user, db_name)
            if tenant_bodega_id is None:
                tenant_bodega_id = _ensure_principal_bodega_in_company_db(db_name)

        field_values = _tenant_user_field_values(user, tenant_bodega_id)
        empresa_id = getattr(user, "empresa_id", None)

        if finalizar_empresa_bodega:
            if "empresa_id" in available_columns and empresa_id:
                _ensure_empresa_row_in_company_db(db_name, int(empresa_id))
                # Siempre incluir; forzar_… hará bypass FK si hace falta.
                field_values["empresa_id"] = int(empresa_id)
            else:
                field_values.pop("empresa_id", None)
            if "bodega_id" not in available_columns:
                field_values.pop("bodega_id", None)
            elif tenant_bodega_id is not None:
                field_values["bodega_id"] = tenant_bodega_id
            else:
                field_values.pop("bodega_id", None)
        else:
            # Sync temprano: nunca tocar empresa_id/bodega_id en tenant.
            field_values.pop("empresa_id", None)
            field_values.pop("bodega_id", None)

        missing_columns = _user_model_columns_missing_in_tenant(available_columns)

        if missing_columns:
            logger.debug(
                "Sync usuario %s en %s vía SQL (columnas pendientes de migrate: %s)",
                user.username,
                db_name,
                ", ".join(sorted(missing_columns)),
            )
            _sync_user_to_company_db_raw(
                db_name,
                {
                    **_defaults_sync_tenant_user(field_values, available_columns),
                    "id": user.id,
                },
                available_columns,
            )
        else:
            defaults = _defaults_sync_tenant_user(field_values, available_columns)
            User._base_manager.using(db_name).update_or_create(
                id=user.id,
                defaults=defaults,
            )
        if empresa_id:
            forzar_empresa_bodega_usuario_en_tenant(user, empresa_id=int(empresa_id))
        logger.info(
            "Usuario %s (id=%s) sincronizado en BD %s", user.username, user.id, db_name
        )
    except Exception as e:
        # Solo reset tenant; no cerrar default: mismo request seguía con ORM a
        # default (p. ej. UserSerializer en switch-company).
        reset_company_db_connection(db_name)
        msg = str(e)
        if "does not exist" in msg:
            logger.debug(
                "Sync usuario %s omitido (schema tenant incompleto): %s",
                getattr(user, "username", user.pk),
                e,
            )
        else:
            logger.warning(
                "No se pudo sincronizar usuario %s en BD empresa: %s",
                getattr(user, "username", user.pk),
                e,
                exc_info=True,
            )


def _reuse_deleted_user_row_in_company_db(db_name, old_id, new_user):
    """Reutiliza la fila de users_user en la BD empresa que estaba is_deleted=True:

    actualiza FKs que apuntan a old_id para que apunten a new_user.id, luego actualiza
    la fila users_user (id, datos, is_deleted=False).
    """
    from django.db import connections

    new_id = new_user.id
    conn = connections[db_name]

    with conn.cursor() as cursor:
        # 1) Actualizar FKs que apuntan al id viejo (para que queden con el id nuevo)
        try:
            cursor.execute(
                "UPDATE log_evento SET usuario_id = %s WHERE usuario_id = %s",
                [new_id, old_id],
            )
        except Exception:
            pass  # tabla puede no existir en esta BD
        try:
            cursor.execute(
                "UPDATE audit_logentry SET actor_id = %s WHERE actor_id = %s",
                [new_id, old_id],
            )
        except Exception:
            pass

        tenant_bodega_id = None
        available_columns = _get_company_user_table_columns(db_name)
        field_values = _tenant_user_field_values(new_user, tenant_bodega_id)
        field_values["is_deleted"] = False
        # Reuse en sync temprano: no tocar empresa_id/bodega_id.
        field_values.pop("empresa_id", None)
        field_values.pop("bodega_id", None)

        update_values = {}
        if "id" in available_columns:
            update_values["id"] = new_id
        for key, value in _defaults_sync_tenant_user(
            field_values, available_columns
        ).items():
            if key in available_columns and key != "id":
                update_values[key] = value

        set_clause = ", ".join(f"{column} = %s" for column in update_values)
        cursor.execute(
            f"UPDATE users_user SET {set_clause} WHERE id = %s",
            [*update_values.values(), old_id],
        )


def tenant_listo_para_empresa_bodega(db_name: str) -> bool:
    """
    True si el tenant ya tiene columnas empresa_id/bodega_id (migrate completo).
    """
    if not db_name:
        return False
    # Evitar schema cacheado de una conexión abierta durante migrate.
    reset_company_db_connection(db_name)
    if not company_db_table_exists(db_name, "users_user"):
        return False
    cols = _get_company_user_table_columns(db_name)
    return "empresa_id" in cols and "bodega_id" in cols


def finalizar_asignacion_empresa_bodega_usuarios(empresa_id: int) -> dict:
    """Paso final post-provision/sync del tenant.

    Asigna ``empresa_id`` + ``bodega_id`` en default (si faltan) y los refleja en
    ``users_user`` de la BD empresa. Solo debe llamarse cuando migrate + semillas +
    catálogos del tenant ya terminaron.
    """
    from django.conf import settings
    from django.db import connections
    from django.db.models import Q

    from ewoa.core.services.company_db_resolver import get_company_db_name
    from ewoa.users.models import User

    resultado = {
        "empresa_id": int(empresa_id),
        "ok": False,
        "usuarios": 0,
        "tenant_ok": 0,
        "bulk_updated": 0,
        "skipped": False,
        "reason": "",
    }

    def _resolve_db() -> str | None:
        alias = f"empresa_{int(empresa_id)}"
        if alias in getattr(settings, "DATABASES", {}):
            return alias
        name = get_company_db_name(int(empresa_id))
        if name:
            return name
        # Fallback SQL: evita ORM si default tiene migrate pendiente.
        try:
            with connections["default"].cursor() as cursor:
                cursor.execute(
                    """
                    SELECT bd_schema FROM core_suscriptorempresa
                    WHERE id = %s LIMIT 1
                    """,
                    [int(empresa_id)],
                )
                row = cursor.fetchone()
            if not row or not (row[0] or "").strip():
                return None
            from ewoa.core.models.suscriptor import SuscriptorEmpresa
            from ewoa.core.routers import ensure_company_database

            empresa = SuscriptorEmpresa(id=int(empresa_id), bd_schema=row[0].strip())
            return ensure_company_database(empresa)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "No se resolvió alias tenant empresa_id=%s: %s",
                empresa_id,
                exc,
            )
            return None

    db_name = _resolve_db()
    if not db_name:
        resultado["skipped"] = True
        resultado["reason"] = "sin_alias_tenant"
        return resultado
    if not tenant_listo_para_empresa_bodega(db_name):
        resultado["skipped"] = True
        resultado["reason"] = "tenant_schema_incompleto"
        logger.info(
            "Paso final empresa/bodega diferido empresa_id=%s: "
            "schema tenant incompleto (%s)",
            empresa_id,
            db_name,
        )
        return resultado

    _ensure_empresa_row_in_company_db(db_name, int(empresa_id))
    tenant_bodega_id = _ensure_principal_bodega_in_company_db(db_name)

    qs = User.all_objects.filter(is_deleted=False).filter(
        Q(empresa_id=empresa_id)
        | Q(username__startswith=f"{empresa_id}_")
        | Q(email__istartswith=f"{empresa_id}_")
    )
    for user in qs:
        resultado["usuarios"] += 1
        try:
            if not getattr(user, "empresa_id", None):
                user.empresa_id = int(empresa_id)
                user.save(update_fields=["empresa_id"])
            if not getattr(user, "bodega_id", None):
                asignar_bodega_desde_empresa_tenant(user, int(empresa_id))
                user.refresh_from_db(fields=["bodega_id"])
            sync_user_to_company_db(user, finalizar_empresa_bodega=True)
            if forzar_empresa_bodega_usuario_en_tenant(
                user,
                empresa_id=int(empresa_id),
                bodega_id=tenant_bodega_id,
            ):
                resultado["tenant_ok"] += 1
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Paso final empresa/bodega falló user=%s empresa=%s: %s",
                getattr(user, "username", user.pk),
                empresa_id,
                exc,
            )

    # Barrido masivo: cubre filas del tenant que el loop no tocó o falló FK.
    resultado["bulk_updated"] = _update_user_empresa_bodega_raw(
        db_name,
        username_prefix=str(int(empresa_id)),
        empresa_id=int(empresa_id),
        bodega_id=int(tenant_bodega_id) if tenant_bodega_id is not None else None,
    )
    if resultado["bulk_updated"] and not resultado["tenant_ok"]:
        resultado["tenant_ok"] = resultado["bulk_updated"]

    resultado["ok"] = True
    logger.info(
        "Paso final empresa/bodega empresa_id=%s usuarios=%s tenant_ok=%s bulk=%s",
        empresa_id,
        resultado["usuarios"],
        resultado["tenant_ok"],
        resultado["bulk_updated"],
    )
    return resultado


def ordenar_permisos_jerarquia(apps_data):
    """Ordena los permisos en estructura jerárquica.

    Args:
        apps_data (dict): Diccionario con datos de apps y modelos

    Returns:
        list: Lista ordenada de apps con modelos y acciones ordenados
    """
    apps_list = []

    for app_label, app_data in apps_data.items():
        modelos_list = []

        for modelo_nombre, modelo_data in app_data["modelos"].items():
            # Ordenar acciones: Ver, Crear, Modificar, Eliminar
            acciones_ordenadas = sorted(
                modelo_data["acciones"],
                key=lambda x: {
                    "Ver": 0,
                    "Crear": 1,
                    "Modificar": 2,
                    "Eliminar": 3,
                }.get(x["nombre_espanol"].split(" ")[0], 4),
            )

            modelos_list.append(
                {"nombre": modelo_data["nombre"], "acciones": acciones_ordenadas}
            )

        apps_list.append(
            {
                "nombre": app_data["nombre"],
                "app_label": app_data["app_label"],
                "modelos": sorted(modelos_list, key=lambda x: x["nombre"]),
            }
        )

    # Ordenar apps
    apps_list.sort(key=lambda x: x["nombre"])

    return apps_list
