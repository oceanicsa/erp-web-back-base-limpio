"""
Servicio para resolver dinámicamente la conexión a la DB de una empresa.
"""

import logging
import os
from typing import Optional

from django.conf import settings
from django.db import connections
from django.db.utils import DatabaseError
from django.utils.connection import ConnectionDoesNotExist

from ewoa.core.services.admin_db_service import AdminDbService

logger = logging.getLogger(__name__)


class CompanyDbResolver:
    """
    Resuelve y configura dinámicamente la conexión a la DB de una empresa.
    """

    @classmethod
    def resolve_company_db(cls, company_id: int) -> str:
        """Resuelve y configura la conexión a la DB de una empresa desde su company_id.

        Args:
            company_id: ID de SuscriptorEmpresa en Admin DB

        Returns:
            Nombre de la conexión configurada (ej. "empresa_15")

        Raises:
            ValueError: Si la empresa no existe o no se pueden obtener credenciales
            DatabaseError: Si hay error al conectar
        """
        from ewoa.core.routers import purge_company_db_alias

        db_name = f"empresa_{company_id}"

        empresa_data = cls._get_empresa_credentials(company_id)
        if not empresa_data:
            raise ValueError(f"Empresa con ID {company_id} no encontrada en Admin DB")

        expected_name = (empresa_data.get("bd_schema") or "").strip()
        if not expected_name:
            raise ValueError(f"Empresa {company_id} sin bd_schema en Admin DB")

        try:
            from ewoa.core.dead_db_registry import (
                clear_db_schema_dead,
                is_db_schema_dead,
            )

            if is_db_schema_dead(expected_name):
                logger.info(
                    "bd_schema %r marcado muerto en cache; verificando conexión real "
                    "(empresa id=%s)",
                    expected_name,
                    company_id,
                )
                purge_company_db_alias(db_name)
                try:
                    cls._configure_company_db(db_name, empresa_data)
                    with connections[db_name].cursor() as cursor:
                        cursor.execute("SELECT 1;")
                    clear_db_schema_dead(expected_name)
                    logger.info(
                        "Auto-recuperación: BD %r responde; marca dead retirada "
                        "(empresa %s)",
                        expected_name,
                        company_id,
                    )
                    return db_name
                except Exception as recovery_exc:
                    purge_company_db_alias(db_name)
                    logger.warning(
                        "BD %r sigue inaccesible tras reintento (empresa %s): %s",
                        expected_name,
                        company_id,
                        recovery_exc,
                    )
                    raise ValueError(
                        f"Base de datos de empresa {company_id} marcada como eliminada"
                    ) from recovery_exc
        except ValueError:
            raise
        except Exception:
            pass

        existing = settings.DATABASES.get(db_name)
        if existing and (existing.get("NAME") or "").strip() != expected_name:
            logger.warning(
                "resolve_company_db: alias %s tenía NAME=%r != admin %r; purga.",
                db_name,
                existing.get("NAME"),
                expected_name,
            )
            purge_company_db_alias(db_name)

        if db_name in connections.databases:
            try:
                with connections[db_name].cursor() as cursor:
                    cursor.execute("SELECT 1;")
                from ewoa.core.dead_db_registry import clear_db_schema_dead

                clear_db_schema_dead(expected_name)
                logger.debug(
                    "Conexión a DB empresa %s ya configurada y disponible: %s",
                    company_id,
                    db_name,
                )
                return db_name
            except DatabaseError as e:
                msg = str(e).lower()
                stale_db = (
                    "does not exist" in msg
                    or "invalidcatalogname" in msg
                    or "server login has been failing" in msg
                )
                if stale_db:
                    logger.warning(
                        "DB stale para %s (%s): ya no existe. "
                        "Limpieza y reconfiguración.",
                        company_id,
                        db_name,
                    )
                    from ewoa.core.dead_db_registry import mark_db_schema_dead

                    cfg = settings.DATABASES.get(db_name) or {}
                    dead_name = cfg.get("NAME")
                    if dead_name:
                        mark_db_schema_dead(dead_name)
                    purge_company_db_alias(db_name)
                else:
                    raise

        cls._configure_company_db(db_name, empresa_data)

        from ewoa.core.dead_db_registry import clear_db_schema_dead

        clear_db_schema_dead(expected_name)
        logger.info("Conexión a DB empresa %s configurada: %s", company_id, db_name)
        return db_name

    @classmethod
    def _get_empresa_credentials(cls, company_id: int) -> Optional[dict]:
        """Obtiene las credenciales de la empresa desde Admin DB.

        Args:
            company_id: ID de SuscriptorEmpresa

        Returns:
            Dict con credenciales o None si no existe
        """
        AdminDbService._ensure_admin_connection()

        try:
            with connections[AdminDbService.ADMIN_DB_NAME].cursor() as cursor:
                cursor.execute(
                    """
                    SELECT se.id, se.bd_schema, se.bd_host, se.bd_port,
                           s.bd_user_name, s.bd_password_user
                    FROM core_suscriptorempresa se
                    INNER JOIN core_suscriptor s ON se.suscriptor_id = s.id
                    WHERE se.id = %s
                    """,
                    [company_id],
                )
                result = cursor.fetchone()

                if not result:
                    return None

                return {
                    "id": result[0],
                    "bd_schema": result[1],
                    "bd_host": result[2],
                    "bd_port": result[3],
                    "bd_user_name": result[4],
                    "bd_password_user": result[5],
                }

        except DatabaseError as e:
            logger.error(
                f"Error al obtener credenciales de empresa {company_id}: {str(e)}"
            )
            raise

    @classmethod
    def _configure_company_db(cls, db_name: str, empresa_data: dict) -> None:
        """Configura la conexión a la DB de la empresa en settings.DATABASES.

        Args:
            db_name: Nombre de la conexión (ej. "empresa_15")
            empresa_data: Dict con credenciales de la empresa
        """
        from cryptography.fernet import Fernet

        # Obtener clave Fernet para desencriptar password
        fernet_key = settings.FERNET_KEY
        if isinstance(fernet_key, str):
            fernet_key = fernet_key.encode()
        fernet = Fernet(fernet_key)

        # Desencriptar password
        try:
            db_password = fernet.decrypt(
                empresa_data["bd_password_user"].encode()
            ).decode()
        except Exception as e:
            logger.error(f"Error al desencriptar password de empresa: {str(e)}")
            raise ValueError("Error al desencriptar credenciales de la empresa")

        # Usar COMPANY_DB_HOST y COMPANY_DB_PORT si están definidos (útil en Docker)
        default_db = settings.DATABASES.get("default", {})
        default_host = default_db.get("HOST")
        default_port = default_db.get("PORT")

        host = (
            getattr(settings, "COMPANY_DB_HOST", None)
            or default_host
            or empresa_data["bd_host"]
        )
        port = (
            getattr(settings, "COMPANY_DB_PORT", None)
            or default_port
            or empresa_data["bd_port"]
        )

        options = {"options": "-c search_path=public"}
        # SSL solo en RDS directo; con PgBouncer (host=pgbouncer) no hace falta
        if host != "pgbouncer":
            sslmode = getattr(settings, "COMPANY_DB_SSLMODE", None) or os.environ.get(
                "COMPANY_DB_SSLMODE"
            )
            if sslmode:
                options["sslmode"] = sslmode

        settings.DATABASES[db_name] = {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": empresa_data["bd_schema"],
            "USER": empresa_data["bd_user_name"],
            "PASSWORD": db_password,
            "HOST": host,
            "PORT": str(port) if port else "5432",
            "ATOMIC_REQUESTS": False,
            "CONN_MAX_AGE": getattr(settings, "CONN_MAX_AGE", 60),
            "TIME_ZONE": "America/Bogota",
            "CONN_HEALTH_CHECKS": True,
            "AUTOCOMMIT": True,
            "OPTIONS": options,
        }

        schema = empresa_data["bd_schema"]
        logger.debug(
            "DB empresa configurada: %s -> %s:%s/%s",
            db_name,
            host,
            port,
            schema,
        )


# Admin suscriptor estado 0 = ACTIVO (EstadoSuscriptorChoices.ACTIVO)
ESTADO_SUSCRIPTOR_ACTIVO = 0


def get_empresas_activas_desde_admin() -> list[dict]:
    """Obtiene desde la BD del Admin el listado de SuscriptorEmpresa activas
    (activo=true, suscriptor.estado=ACTIVO). Requiere ADMIN_DATABASE_URL.

    Returns:
        Lista de dicts con al menos {"id": int, "bd_schema": str, "nit": str}
        por empresa activa. Vacía si no hay Admin o no hay empresas.
    """
    AdminDbService._ensure_admin_connection()
    try:
        with connections[AdminDbService.ADMIN_DB_NAME].cursor() as cursor:
            cursor.execute(
                """
                SELECT se.id, se.bd_schema, se.nit
                FROM core_suscriptorempresa se
                INNER JOIN core_suscriptor s ON se.suscriptor_id = s.id
                WHERE se.activo = true AND s.estado = %s
                ORDER BY se.id
                """,
                [ESTADO_SUSCRIPTOR_ACTIVO],
            )
            return [
                {"id": row[0], "bd_schema": row[1], "nit": row[2] or ""}
                for row in cursor.fetchall()
            ]
    except Exception as e:
        logger.warning("No se pudo obtener empresas activas desde Admin: %s", e)
        return []


def attempt_recover_company_tenant(company_id: int) -> bool:
    """Si bd_schema está marcada muerta, prueba conexión real (como resolve_company_db).

    Retorna True cuando el tenant puede usarse (no estaba muerta o se recuperó).
    """
    from ewoa.core.dead_db_registry import is_db_schema_dead
    from ewoa.core.models.suscriptor import SuscriptorEmpresa

    try:
        empresa = (
            SuscriptorEmpresa.objects.using("default")
            .filter(pk=int(company_id))
            .only("id", "bd_schema")
            .first()
        )
    except Exception:
        return False
    if not empresa or not (empresa.bd_schema or "").strip():
        return False
    schema = str(empresa.bd_schema).strip()
    if not is_db_schema_dead(schema):
        return True
    try:
        CompanyDbResolver.resolve_company_db(int(company_id))
        return True
    except (ValueError, DatabaseError) as exc:
        logger.debug(
            "attempt_recover_company_tenant(%s) schema=%r falló: %s",
            company_id,
            schema,
            exc,
        )
        return False


def resolve_company_db_alias(company_id: Optional[int]) -> Optional[str]:
    """Alias de BD tenant listo para ORM ``.using()`` / ``connections[alias]``.

    Reintenta con ``resolve_company_db`` si ``ensure`` devolvió nombre sin registrar
    alias.
    """
    if company_id is None:
        return None
    alias = get_company_db_name(company_id)
    if alias and alias in settings.DATABASES:
        try:
            with connections[alias].cursor() as cursor:
                cursor.execute("SELECT 1;")
            return alias
        except (DatabaseError, ConnectionDoesNotExist):
            from ewoa.core.routers import purge_company_db_alias

            purge_company_db_alias(alias)
    try:
        return CompanyDbResolver.resolve_company_db(int(company_id))
    except (ValueError, DatabaseError) as e:
        logger.debug(
            "resolve_company_db_alias(%s) sin resultado: %s",
            company_id,
            e,
        )
    return None


def get_company_db_name(company_id: Optional[int]) -> Optional[str]:
    """Devuelve el alias de BD de la empresa (ej.

    "empresa_14") a partir del company_id. No lanza excepciones: si company_id es None o
    la empresa no existe, retorna None.

    Prioriza la fila en BD default + ensure_company_database (corrige NAME obsoleto en
    settings frente a bd_schema). Si falla, usa resolve_company_db (SQL admin).
    """
    if company_id is None:
        return None
    empresa = get_empresa_from_default(company_id)
    if empresa:
        try:
            from ewoa.core.routers import ensure_company_database

            alias = ensure_company_database(empresa)
            if alias and alias in settings.DATABASES:
                return alias
            if alias:
                logger.warning(
                    "get_company_db_name: ensure devolvió %s sin DATABASES; "
                    "resolve admin (empresa id=%s)",
                    alias,
                    company_id,
                )
        except Exception as e:
            logger.warning(
                "get_company_db_name: ensure falló id=%s (%s); resolve admin",
                company_id,
                e,
            )
    try:
        return CompanyDbResolver.resolve_company_db(company_id)
    except (ValueError, DatabaseError) as e:
        logger.debug(
            "get_company_db_name(%s) sin resultado: %s",
            company_id,
            e,
        )
    return None


def get_empresa_from_default(company_id: Optional[int]):
    """Obtiene la instancia de SuscriptorEmpresa desde la BD default por id.

    Retorna None si company_id es None o la empresa no existe.

    Usa only()/defer mínimo vía SQL raw si el ORM falla por columnas de migraciones
    pendientes (p. ej. ia_consultas_activo).
    """
    if company_id is None:
        return None
    from ewoa.core.models.suscriptor import SuscriptorEmpresa

    try:
        return (
            SuscriptorEmpresa.objects.using("default")
            .only(
                "id",
                "bd_schema",
                "bd_host",
                "bd_port",
                "nit",
                "activo",
                "ciudad_id",
                "razon_social",
                "direccion",
                "telefono",
                "email",
            )
            .filter(id=company_id)
            .first()
        )
    except Exception:
        from django.db import connections

        try:
            with connections["default"].cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, bd_schema, bd_host, bd_port, nit, activo,
                           ciudad_id, razon_social, direccion, telefono, email
                    FROM core_suscriptorempresa
                    WHERE id = %s
                    LIMIT 1
                    """,
                    [company_id],
                )
                row = cursor.fetchone()
            if not row:
                return None
            empresa = SuscriptorEmpresa(
                id=int(row[0]),
                bd_schema=row[1],
                bd_host=row[2],
                bd_port=row[3],
                nit=row[4] or "",
                activo=bool(row[5]) if row[5] is not None else True,
                ciudad_id=row[6],
                razon_social=row[7] or "",
                direccion=row[8] or "",
                telefono=row[9] or "",
                email=row[10] or "",
            )
            return empresa
        except Exception as exc:
            logger.warning(
                "get_empresa_from_default(%s) falló: %s",
                company_id,
                exc,
            )
            return None


def _faclatam_id_sql(ciudad_id: int, alias: str) -> Optional[int]:
    """
    ``faclatam_id`` en ``ttp_ciudad`` vía SQL (evita router multi-tenant).
    """
    try:
        with connections[alias].cursor() as cursor:
            cursor.execute(
                "SELECT faclatam_id FROM ttp_ciudad WHERE id = %s",
                [ciudad_id],
            )
            row = cursor.fetchone()
        if row and row[0] is not None:
            return int(row[0])
    except Exception as exc:
        logger.debug(
            "faclatam_id ciudad %s en %s: %s",
            ciudad_id,
            alias,
            exc,
        )
    return None


def faclatam_municipality_id_ciudad(
    ciudad_id: Optional[int],
    *,
    using_db: Optional[str] = None,
) -> Optional[int]:
    """municipality_id Faclatam (faclatam_id) desde ``ttp_ciudad.id``.

    ``SuscriptorEmpresa.ciudad_id`` vive en catálogo (default/admin_db). Ciudades de
    empleado/contrato suelen estar en BD tenant: probar todas.
    """
    if not ciudad_id:
        return None

    aliases: list[str] = ["default"]
    try:
        AdminDbService._ensure_admin_connection()
        if AdminDbService.ADMIN_DB_NAME not in aliases:
            aliases.append(AdminDbService.ADMIN_DB_NAME)
    except (ValueError, DatabaseError, ConnectionDoesNotExist):
        pass
    if using_db and using_db not in aliases:
        aliases.append(using_db)

    for alias in aliases:
        if alias not in connections:
            continue
        found = _faclatam_id_sql(ciudad_id, alias)
        if found is not None:
            return found
    return None
