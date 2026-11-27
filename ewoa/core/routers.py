"""Router para manejar múltiples bases de datos según el usuario.

Cada empresa tiene su propia BD con usuario/contraseña del suscriptor (creados por el
admin).
"""

# pylint: disable=broad-exception-caught,too-many-branches
# pylint: disable=too-many-nested-blocks,too-many-return-statements
# pylint: disable=protected-access,logging-fstring-interpolation

import logging

from django.conf import settings
from django.db import connections, transaction
from django.db.utils import DatabaseError

from ewoa.core.dead_db_registry import is_db_schema_dead, mark_db_schema_dead

logger = logging.getLogger(__name__)

# Modelos de la app ``mcp`` que referencian ``users.User`` y viven con él en
# ``default``. El resto de la app (``McpAuditEntry``) es dato del tenant.
MCP_MODELOS_EN_DEFAULT = frozenset({"mcpclient", "mcpconexion", "mcprefreshtoken"})
INTEGRACION_MODELOS_EN_DEFAULT = frozenset({"integracioncliente"})


def purge_company_db_alias(alias: str) -> None:
    """Cierra y elimina el alias de conexión para no dejar estado stale en
    Django/pgbouncer cuando la BD PostgreSQL ya no existe.

    No usar connections[alias] directamente: si la conexión no existe, Django intentaría
    crearla (conectar a la BD) y fallaría con ProgrammingError cuando la BD ya fue
    eliminada.
    """
    if not alias or alias == "default":
        return
    try:
        # Intentar cerrar wrapper existente sin crear conexiones nuevas innecesarias.
        try:
            conn = connections[alias]
            if conn is not None:
                conn.close()
        except Exception:
            pass

        raw = getattr(connections, "_connections", None)
        if raw:
            # Django puede guardar wrappers por atributos (Local) o como mapping.
            try:
                if hasattr(raw, alias):
                    try:
                        existing = getattr(raw, alias)
                        if existing is not None:
                            existing.close()
                    except Exception:
                        pass
                    try:
                        delattr(raw, alias)
                    except Exception:
                        pass
            except Exception:
                pass
            try:
                if alias in raw:
                    try:
                        existing = raw.get(alias)
                        if existing is not None:
                            existing.close()
                    except Exception:
                        pass
                    try:
                        raw.pop(alias, None)
                    except Exception:
                        pass
            except Exception:
                pass
        settings.DATABASES.pop(alias, None)
    except Exception:
        pass


def purge_company_aliases_by_postgres_db_name(pg_db_name: str) -> list[str]:
    """
    Marca un nombre de BD PostgreSQL como eliminado y purga todos los alias empresa_*
    cuyo NAME coincide.
    """
    if not pg_db_name or not str(pg_db_name).strip():
        return []
    removed: list[str] = []
    try:
        mark_db_schema_dead(pg_db_name)
    except Exception:
        pass
    for alias, cfg in list(settings.DATABASES.items()):
        if not alias.startswith("empresa_"):
            continue
        if cfg and cfg.get("NAME") == pg_db_name:
            purge_company_db_alias(alias)
            removed.append(alias)
    try:
        raw = getattr(connections, "_connections", None)
        if raw:
            # Caso storage tipo mapping
            try:
                for alias in list(raw.keys()):
                    if not str(alias).startswith("empresa_"):
                        continue
                    wrapper = raw.get(alias)
                    if wrapper is None:
                        continue
                    sd = getattr(wrapper, "settings_dict", None) or {}
                    if sd.get("NAME") == pg_db_name and alias not in removed:
                        purge_company_db_alias(alias)
                        removed.append(alias)
            except Exception:
                pass

            # Caso storage local por atributos
            try:
                for alias in list(vars(raw).keys()):
                    if not str(alias).startswith("empresa_"):
                        continue
                    wrapper = getattr(raw, alias, None)
                    if wrapper is None:
                        continue
                    sd = getattr(wrapper, "settings_dict", None) or {}
                    if sd.get("NAME") == pg_db_name and alias not in removed:
                        purge_company_db_alias(alias)
                        removed.append(alias)
            except Exception:
                pass
    except Exception:
        pass
    return removed


def ensure_company_database(empresa):
    """Asegura que la BD de la empresa esté en settings.DATABASES.

    Devuelve el nombre de la BD (ej. empresa_15). Usado por el router y por
    sync_user_to_company_db.

    Si el alias ya existía con otro NAME (p. ej. estado obsoleto tras eliminar otra
    empresa o reasignar credenciales), purga y reconfigura para no seguir conectando al
    Postgres equivocado aunque la clave empresa_{id} siga presente.
    """
    if not empresa:
        return None
    db_name = f"empresa_{empresa.id}"
    expected_name = (empresa.bd_schema or "").strip()
    if not expected_name:
        logger.error("ensure_company_database: empresa id=%s sin bd_schema", empresa.id)
        return None

    existing = settings.DATABASES.get(db_name)
    if existing:
        current_name = (existing.get("NAME") or "").strip()
        if current_name != expected_name:
            logger.warning(
                "Alias %s desincronizado: NAME en memoria=%r != bd_schema en fila=%r; "
                "se purga y se vuelve a configurar.",
                db_name,
                current_name,
                expected_name,
            )
            purge_company_db_alias(db_name)

    if db_name in settings.DATABASES:
        if settings.DATABASES[db_name].get("ATOMIC_REQUESTS"):
            settings.DATABASES[db_name]["ATOMIC_REQUESTS"] = False
            try:
                connections[db_name].close()
            except Exception:
                pass
    else:
        add_company_db_config(_empresa_with_suscriptor(empresa), db_name)
    if db_name not in settings.DATABASES:
        logger.error(
            "ensure_company_database: alias %s no quedó en DATABASES (empresa id=%s)",
            db_name,
            empresa.id,
        )
        return None
    return db_name


def _empresa_with_suscriptor(empresa):
    """
    Carga suscriptor desde admin (default) sin consultas extra en BD empresa.
    """
    if empresa is None:
        return None
    if getattr(empresa, "_suscriptor_precargado", False):
        return empresa
    from ewoa.core.models.suscriptor import SuscriptorEmpresa

    loaded = (
        SuscriptorEmpresa.objects.using("default")
        .select_related("suscriptor")
        .filter(pk=empresa.pk)
        .first()
    )
    if loaded is not None:
        loaded._suscriptor_precargado = True
        return loaded
    return empresa


def add_company_db_config(empresa, db_name):
    """
    Agrega la configuración de la BD de la empresa a settings.DATABASES.
    """
    try:
        from cryptography.fernet import Fernet

        empresa = _empresa_with_suscriptor(empresa)
        default_db = settings.DATABASES.get("default", {})
        default_host = default_db.get("HOST")
        default_port = default_db.get("PORT")

        host = (
            getattr(settings, "COMPANY_DB_HOST", None)
            or default_host
            or empresa.bd_host
        )
        port = (
            getattr(settings, "COMPANY_DB_PORT", None)
            or default_port
            or empresa.bd_port
        )

        if host != empresa.bd_host or str(port or "") != str(empresa.bd_port or ""):
            settings.DATABASES.pop(db_name, None)

        suscriptor = empresa.suscriptor
        fernet_key = settings.FERNET_KEY
        if not fernet_key:
            raise ValueError(
                "FERNET_KEY vacía: defínala en el entorno (.envs/.../.django). "
                "Debe ser la misma clave con la que admin cifra bd_password_user."
            )
        if isinstance(fernet_key, str):
            fernet_key = fernet_key.encode()
        try:
            fernet = Fernet(fernet_key)
        except (ValueError, TypeError) as exc:
            raise ValueError(
                "FERNET_KEY inválida (debe ser 32 bytes url-safe base64). "
                "Use la misma clave que admin-back."
            ) from exc
        db_password = fernet.decrypt(suscriptor.bd_password_user.encode()).decode()

        settings.DATABASES[db_name] = {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": empresa.bd_schema,
            "USER": suscriptor.bd_user_name,
            "PASSWORD": db_password,
            "HOST": host,
            "PORT": str(port) if port else "5432",
            # False: evita atomic implícito por petición que bloquea el router
            # tras un error SQL.
            "ATOMIC_REQUESTS": False,
            "CONN_MAX_AGE": getattr(settings, "CONN_MAX_AGE", 60),
            "TIME_ZONE": "America/Bogota",
            "CONN_HEALTH_CHECKS": True,
            "AUTOCOMMIT": True,
            "OPTIONS": {"options": "-c search_path=public"},
        }
    except Exception as e:
        logger.error(f"Error al agregar configuración de base de datos: {str(e)}")
        raise


def _alias_configured(db_alias: str) -> bool:
    return bool(db_alias) and db_alias in settings.DATABASES


def _alias_in_failed_atomic(db_alias: str) -> bool:
    """
    True si la conexión está en un atomic abierto que requiere rollback.
    """
    if not _alias_configured(db_alias):
        return False
    try:
        conn = transaction.get_connection(db_alias)
        return bool(conn.in_atomic_block and conn.needs_rollback)
    except Exception:
        return False


class DynamicDatabaseRouter:
    """
    Router que determina qué base de datos usar según el usuario.
    """

    def db_for_read(self, model, **hints):
        """
        Sugiere la base de datos para operaciones de lectura.
        """
        # Sessions SIEMPRE en default: evita 500 cuando /api/internal/ se ejecuta
        # con thread locals de otra request que usaba BD de empresa eliminada
        if model._meta.app_label == "sessions":
            return "default"

        # Credenciales OAuth del servidor MCP en default; su bitácora de llamadas
        # va a la BD de la empresa, igual que ewoa.audit.
        if model._meta.app_label == "mcp":
            if model._meta.model_name in MCP_MODELOS_EN_DEFAULT:
                return "default"
            return self._get_database_for_user()

        if model._meta.app_label == "integraciones":
            if model._meta.model_name in INTEGRACION_MODELOS_EN_DEFAULT:
                return "default"
            return self._get_database_for_user()

        # Suscriptor, certificados, auditoría, users y log admin → BD principal
        if model._meta.app_label == "core" and model._meta.model_name in [
            "suscriptor",
            "suscriptorempresa",
            "suscriptorcontacto",
            "suscriptorrestriccion",
            "servererrorlog",
        ]:
            return "default"

        # User solo en default (login). LogAcceso, audit y resto users → tenant
        # (el usuario se sincroniza allí al crearse para que las FK funcionen).
        if model._meta.app_label == "audit":
            return self._get_database_for_user()

        if model._meta.app_label == "users":
            if model._meta.model_name in ("user", "restablecerpass"):
                return "default"
            return self._get_database_for_user()

        # El log de admin siempre va en la BD principal
        if model._meta.app_label == "admin" and model._meta.model_name == "logentry":
            return "default"

        # Índice global de tokens QR / webhook Wompi (resolución de tenant sin login)
        if model._meta.app_label == "pos_qr" and model._meta.model_name in (
            "qrtabletokenindex",
            "pasarelawompiwebhookindex",
        ):
            return "default"

        if (
            model._meta.app_label == "pos"
            and model._meta.model_name == "printbridgetenantkeyindex"
        ):
            return "default"

        if (
            model._meta.app_label == "facturacion_qr"
            and model._meta.model_name == "facturacionqrpublictokenindex"
        ):
            return "default"

        if (
            model._meta.app_label == "agenda"
            and model._meta.model_name == "agendapublictokenindex"
        ):
            return "default"

        if (
            model._meta.app_label == "contabilidad"
            and model._meta.model_name == "erppymewebhookindex"
        ):
            return "default"

        if (
            model._meta.app_label == "integraciones"
            and model._meta.model_name in INTEGRACION_MODELOS_EN_DEFAULT
        ):
            return "default"

        return self._get_database_for_user()

    def db_for_write(self, model, **hints):
        """
        Sugiere la base de datos para operaciones de escritura.
        """
        # Misma lógica que db_for_read
        return self.db_for_read(model, **hints)

    def allow_relation(self, obj1, obj2, **hints):
        """
        Permite relaciones entre objetos si están en la misma base de datos.
        """
        return True

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        """
        Asegura que las migraciones van a la base de datos correcta.
        """
        # Las tablas OAuth de mcp solo tienen sentido junto a users.User.
        if app_label == "mcp" and model_name in MCP_MODELOS_EN_DEFAULT:
            return db == "default"

        if (
            app_label == "integraciones"
            and model_name in INTEGRACION_MODELOS_EN_DEFAULT
        ):
            return db == "default"

        if app_label == "contabilidad" and model_name == "erppymewebhookindex":
            return db == "default"

        if app_label == "pos" and model_name == "printbridgetenantkeyindex":
            return db == "default"

        if app_label == "facturacion_qr":
            admin_as_default = getattr(settings, "ADMIN_DB_AS_DEFAULT", False)
            if model_name == "facturacionqrpublictokenindex":
                return db == "default" if admin_as_default else False
            if admin_as_default:
                return db != "default"
            # Alta tenant: un solo alias (DATABASE_URL); tablas de config en default.
            return db == "default"

        if app_label == "agenda":
            admin_as_default = getattr(settings, "ADMIN_DB_AS_DEFAULT", False)
            if model_name == "agendapublictokenindex":
                return db == "default" if admin_as_default else False
            if admin_as_default:
                return db != "default"
            return db == "default"

        if app_label == "integraciones":
            if model_name in INTEGRACION_MODELOS_EN_DEFAULT:
                return db == "default"
            return db != "default"

        if app_label == "core" and model_name == "erpplataformaaccesocontrol":
            return db == "default"

        # Solo permitir migraciones en la base de datos principal por defecto
        return True

    def _get_database_for_user(self):
        """Obtiene la base de datos asociada al usuario actual.

        No usar solo ``get_current_db_name()`` como fuente de verdad: si queda
        desincronizado del ``SuscriptorEmpresa`` del usuario (p. ej. tras eliminar otra
        empresa / estado intermedio), el ORM enrutaba consultas del tenant a ``default``
        y los demás clientes veían datos vacíos.
        """
        if getattr(settings, "ERP_SINGLE_TENANT", False):
            return "default"
        try:
            from ewoa.core.middleware import (
                get_current_db_name,
                get_current_empresa,
                get_current_user,
                is_force_default_db_request,
            )
            from ewoa.core.models.suscriptor import SuscriptorEmpresa

            # Callbacks (Faclatam, webhooks), commands y API interna (p. ej. limpieza
            # masiva) fijan tenant con set_current_db_name sin usuario en thread locals.
            cached_db = get_current_db_name()
            if cached_db:
                if _alias_configured(cached_db) and self._connection_alias_healthy(
                    cached_db
                ):
                    return cached_db
                logger.warning(
                    "DynamicDatabaseRouter: current_db_name=%s no disponible; "
                    "se reevalúa enrutamiento.",
                    cached_db,
                )

            if is_force_default_db_request():
                return "default"

            user = get_current_user()
            empresa = get_current_empresa()
            if not empresa and user and getattr(user, "is_authenticated", False):
                eid = getattr(user, "empresa_id", None)
                if eid:
                    empresa = (
                        SuscriptorEmpresa.objects.using("default")
                        .filter(pk=eid)
                        .first()
                    )

            if not empresa:
                return "default"

            if empresa.bd_schema and is_db_schema_dead(empresa.bd_schema):
                from ewoa.core.services.company_db_resolver import (
                    attempt_recover_company_tenant,
                )

                if not attempt_recover_company_tenant(empresa.id):
                    purge_company_db_alias(f"empresa_{empresa.id}")
                    return "default"

            expected = f"empresa_{empresa.id}"
            cached = get_current_db_name()
            if cached and cached != expected:
                logger.warning(
                    "DynamicDatabaseRouter: se ignora current_db_name=%s "
                    "(tenant esperado %s, user=%s)",
                    cached,
                    expected,
                    getattr(user, "username", None),
                )
                try:
                    purge_company_db_alias(cached)
                except Exception:
                    pass

            ensure_company_database(empresa)

            if _alias_in_failed_atomic(expected):
                return expected

            if not self._connection_alias_healthy(expected):
                purge_company_db_alias(expected)
                self._add_database_config(_empresa_with_suscriptor(empresa), expected)
                if _alias_in_failed_atomic(expected):
                    return expected
                if not self._connection_alias_healthy(expected):
                    if empresa.bd_schema:
                        mark_db_schema_dead(empresa.bd_schema)
                        purge_company_aliases_by_postgres_db_name(empresa.bd_schema)
                    logger.error(
                        "DynamicDatabaseRouter: BD empresa id=%s schema=%s "
                        "no disponible tras reconfigurar alias.",
                        empresa.id,
                        empresa.bd_schema,
                    )
                    return "default"

            return expected

        except Exception as e:
            logger.error("Error al obtener base de datos del usuario: %s", e)
            return "default"

    @staticmethod
    def _connection_alias_healthy(db_alias: str) -> bool:
        if not _alias_configured(db_alias):
            return False
        if _alias_in_failed_atomic(db_alias):
            return True
        try:
            connections[db_alias].cursor().execute("SELECT 1;")
            return True
        except DatabaseError:
            return False
        except Exception:
            return _alias_configured(db_alias)

    def _add_database_config(self, empresa, db_name):
        """
        Delega a add_company_db_config para mantener la BD de la empresa en settings.
        """
        add_company_db_config(empresa, db_name)


def clear_router_cache() -> None:
    """No-op compatibility helper.

    Antes el middleware intentaba limpiar caché del router; en esta implementación la
    prevención de BD stale se maneja con validaciones directas en el router y con
    limpieza de thread locals en el middleware.
    """
    return None
