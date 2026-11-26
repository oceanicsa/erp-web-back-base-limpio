"""Aplica migraciones solo a la BD de una empresa (sin tocar default ni otras empresas).
Si una migración falla por "relation/column already exists", se verifica el esquema
esperado; solo se registra como aplicada si tablas/columnas están completas. Si falta
DDL, se intentan AddField pendientes antes de registrar.

Uso:
    python manage.py migrate_empresa              # Migra todas las empresas (lee IDs de SuscriptorEmpresa en default)
    python manage.py migrate_empresa --exclude 15 # Todas menos la empresa 15 (puede repetirse)
    python manage.py migrate_empresa 33           # Migra solo la empresa 33
    python manage.py migrate_empresa 33 --noinput
    python manage.py migrate_empresa 33 --only common.0003_nomenclaturadireccionesdian --only common.0004_alter_tercerocontrato_table

Historial inconsistente (ej. contabilidad.0004 sin common.0013): ``migrate`` y ``--fake``
siguen validando el grafo. Usar ``--record-applied`` (una empresa o todas)::

    python manage.py migrate_empresa 184 --record-applied common.0013_alter_periodo_mes --noinput
    python manage.py migrate_empresa --record-applied common.0013_alter_periodo_mes --noinput
    python manage.py migrate_empresa 15 --record-applied inventory.0042_merge_20260409_1437 --noinput

Registrar **todas** las migraciones pendientes sin SQL (riesgo: esquema debe coincidir)::

    python manage.py migrate_empresa --record-applied-all \
        --record-applied-exclude-migration inventory.0137_facturacion_masiva_permitir_repetir_periodo \
        --record-applied-exclude-migration inventory.0138_ensure_vista_resumen_folios_if_missing \
        --record-applied-exclude-git-diff dev..fix/pasarela \
        --noinput

    Imagen sin .git: para ``dev..fix/pasarela`` se usa lista embebida (mismo diff).
    Alternativa: ``--record-applied-exclude-from-file /ruta/lista.txt`` (una línea
    por ``APP.nombre_migracion``).

Migración marcada aplicada pero tablas no creadas (ej. triggers: ``type ctm_documento_item does not exist``)::

    python manage.py migrate_empresa --repair-scan --noinput
    python manage.py migrate_empresa --repair-scan-dry-run
    python manage.py migrate_empresa --repair-scan --app contabilidad --noinput
    python manage.py migrate_empresa --repair-migration contabilidad.0004_documentoct_documentoctitem_saldocontable_and_more --noinput
    # Si 0004 falla por ctp_plan_de_cuentas: reparar toda contabilidad en orden (0001→0004)
    python manage.py migrate_empresa --repair-scan --app contabilidad --noinput
    python manage.py migrate_empresa --repair ctm_documento_item:contabilidad.0004_documentoct_documentoctitem_saldocontable_and_more --noinput

Migración marcada aplicada pero el SQL no se ejecutó (ej. falta una columna AddField)::

    python manage.py migrate_empresa 317 --reapply-migration contabilidad.0055_tipoinventario_cuenta_devoluciones_descuentos --noinput
    # Desmarca esa migración y las posteriores de la misma app, luego vuelve a migrar.

Al migrar todas: si la BD física (bd_schema) no existe en Postgres, se omite esa empresa
y el comando sigue con las siguientes (no aborta el proceso completo).
"""

import re
import subprocess
from collections import deque
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction
from django.db.migrations.exceptions import (
    InconsistentMigrationHistory,
    NodeNotFoundError,
)
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.operations.fields import AddField, RemoveField
from django.db.migrations.operations.models import (
    AddConstraint,
    AddIndex,
    CreateModel,
    RenameIndex,
)
from django.db.models import ManyToManyField
from django.db.transaction import TransactionManagementError
from django.db.utils import (
    IntegrityError,
    InterfaceError,
    InternalError,
    OperationalError,
    ProgrammingError,
)

CONTABILIDAD_IA_BLOCK_MIGRATIONS = (
    "contabilidad.0077_contabilidad_ia_auditoria",
    "contabilidad.0078_config_conceptos_venta_cartera",
    "contabilidad.0079_config_conceptos_cxp_cartera",
    "contabilidad.0080_config_conceptos_cxp_activo",
    "contabilidad.0081_contabilidad_ia_auditoria_origen",
)

# git diff dev..fix/pasarela -- ewoa/**/migrations/*.py (imagen Docker sin .git).
RECORD_APPLIED_EXCLUDE_DEV_FIX_PASELA: frozenset[tuple[str, str]] = frozenset(
    {
        ("common", "0025_envio_correo_documento"),
        (
            "core",
            "0033_alter_suscriptorempresa_integraciones_conexiones_programadas_"
            "activo",
        ),
        ("integraciones", "0005_conexion_destino_pull_ejecucion"),
        (
            "inventory",
            "0017_add_company_id_request_uuid_to_faclatam_peticion",
        ),
        ("inventory", "0123_separado_modulo_foundation"),
        ("inventory", "0124_separado_modulo_tablas"),
        ("inventory", "0125_separado_compromiso_timestamps"),
        ("inventory", "0126_separado_abono_quita_activo"),
        ("inventory", "0127_separado_abono_bodega"),
        ("inventory", "0128_separado_abono_fecha"),
        (
            "inventory",
            "0129_documentopago_aplicacion_abono_separado",
        ),
        (
            "inventory",
            "0130_documentopago_unique_incluye_aplicacion_abono",
        ),
        ("inventory", "0131_facturacion_masiva"),
        ("inventory", "0132_facturacion_masiva_periodo_protect"),
        (
            "inventory",
            "0132_whatsapp_envio_doc_electronico_nullable",
        ),
        ("inventory", "0133_merge_20261030_1131"),
        (
            "inventory",
            "0134_default_interfaz_cartera_y_fep_restaurante",
        ),
        (
            "inventory",
            "0135_activar_modo_interfaz_contabilidad_todos_tipos",
        ),
        (
            "inventory",
            "0136_cab_req_documento_externo_compra_clases_456",
        ),
        (
            "inventory",
            "0137_facturacion_masiva_permitir_repetir_periodo",
        ),
        (
            "inventory",
            "0138_ensure_vista_resumen_folios_if_missing",
        ),
        ("nomina", "0025_encabezado_fecha_pago_descripcion"),
        (
            "nomina",
            "0026_alter_liquidacioncontrato_valor_indemnizacion_and_more",
        ),
        ("nomina", "0027_conceptos_ausencia"),
        ("nomina", "0028_diferidos_nov_2026"),
        ("nomina", "0029_diferidos_nov_2026_datos"),
        ("nomina", "0030_alter_tablarangoley_codigo"),
        ("users", "0026_user_limitar_borrar_productos_facturas"),
    }
)

# Si --record-applied-exclude-git-diff no puede ejecutar git (imagen sin .git).
RECORD_APPLIED_EXCLUDE_GIT_KNOWN_RANGES: dict[str, frozenset[tuple[str, str]]] = {
    "dev..fix/pasarela": RECORD_APPLIED_EXCLUDE_DEV_FIX_PASELA,
}


class Command(BaseCommand):
    help = (
        "Aplica migraciones a la BD de empresas. Sin argumentos: todas las empresas (desde SuscriptorEmpresa). "
        "Con ID: solo esa empresa (ej.: migrate_empresa 33). "
        "Con --exclude: al migrar todas, omite esos IDs (ej. empresas de prueba o con historial inconsistente)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "empresa_id",
            nargs="?",
            type=int,
            default=None,
            help="ID de la empresa (SuscriptorEmpresa). Si no se pasa, migra todas las empresas en SuscriptorEmpresa (BD default). Ej.: 33",
        )
        parser.add_argument(
            "--noinput",
            "--no-input",
            action="store_true",
            dest="no_input",
            help="No pedir confirmación.",
        )
        parser.add_argument(
            "--fake-initial",
            action="store_true",
            dest="fake_initial",
            help="Marcar como aplicadas las migraciones iniciales si las tablas ya existen.",
        )
        parser.add_argument(
            "--fake",
            dest="fake_migrations",
            action="append",
            default=[],
            metavar="APP.MIGRATION",
            help="Marcar una migración como aplicada sin ejecutarla (ej.: common.0003_nomenclaturadireccionesdian). Puede repetirse.",
        )
        parser.add_argument(
            "--only",
            dest="only_migrations",
            action="append",
            default=[],
            metavar="APP.MIGRATION",
            help="Ejecutar solo estas migraciones en esa BD (ej.: common.0003_nomenclaturadireccionesdian). Puede repetirse.",
        )
        parser.add_argument(
            "--exclude",
            dest="exclude_empresa_ids",
            action="append",
            type=int,
            default=[],
            metavar="EMPRESA_ID",
            help=(
                "Solo al migrar todas (sin ID): omitir estos SuscriptorEmpresa.id. "
                "Repetir el flag para varias (ej.: --exclude 15 --exclude 20)."
            ),
        )
        parser.add_argument(
            "--record-applied",
            dest="record_applied_migrations",
            action="append",
            default=[],
            metavar="APP.MIGRATION",
            help=(
                "Inserta la fila en django_migrations sin ejecutar SQL (evita check_consistent_history "
                "de migrate --fake). Con ID: solo esa empresa; sin ID: todas. Repetir el flag para varias."
            ),
        )
        parser.add_argument(
            "--app",
            dest="app_label",
            default=None,
            metavar="APP",
            help="Migrar solo esta app (ej.: pos). Si no se indica, migra todas las apps.",
        )
        parser.add_argument(
            "--repair",
            dest="repair_specs",
            action="append",
            default=[],
            metavar="TABLE:APP.MIGRATION",
            help=(
                "Si TABLE no existe, desmarca y re-ejecuta APP.MIGRATION. "
                "Repetir para varias tablas/migraciones."
            ),
        )
        parser.add_argument(
            "--repair-migration",
            dest="repair_migration_specs",
            action="append",
            default=[],
            metavar="APP.MIGRATION",
            help=(
                "Revisa TODAS las tablas CreateModel de esa migración; si falta alguna, "
                "desmarca y re-ejecuta la migración. Repetir para varias migraciones."
            ),
        )
        parser.add_argument(
            "--repair-scan",
            action="store_true",
            dest="repair_scan",
            help=(
                "Recorre migraciones ya aplicadas en django_migrations; si alguna CreateModel "
                "no tiene tabla en Postgres, la re-ejecuta. No hace falta saber el nombre."
            ),
        )
        parser.add_argument(
            "--repair-scan-dry-run",
            action="store_true",
            dest="repair_scan_dry_run",
            help=(
                "Igual que --repair-scan pero solo lista problemas sin corregirlos. "
                "Si no hay otros flags de migración, no ejecuta migrate al final."
            ),
        )
        parser.add_argument(
            "--reapply-migration",
            dest="reapply_migrations",
            action="append",
            default=[],
            metavar="APP.MIGRATION",
            help=(
                "Desmarca APP.MIGRATION y las posteriores de esa app en django_migrations "
                "(sin SQL inverso) y vuelve a ejecutar migrate de esa app. "
                "Útil cuando AddField/AlterField figuran aplicadas pero el cambio no está "
                "en Postgres (ej.: columna faltante). Puede repetirse."
            ),
        )
        parser.add_argument(
            "--verify-contabilidad-ia-block",
            action="store_true",
            dest="verify_contabilidad_ia_block",
            help=(
                "Comprueba tablas/columnas del bloque contabilidad IA "
                "(0077-0081) en la(s) empresa(s). No migra salvo otros flags."
            ),
        )
        parser.add_argument(
            "--fix-contabilidad-ia-block",
            action="store_true",
            dest="fix_contabilidad_ia_block",
            help=(
                "Con --verify-contabilidad-ia-block: crea columnas AddField "
                "faltantes del bloque antes de reportar."
            ),
        )
        parser.add_argument(
            "--record-applied-all",
            action="store_true",
            dest="record_applied_all",
            help=(
                "Registra en django_migrations todas las migraciones del código "
                "que aún no consten (sin ejecutar SQL). Usar solo si el esquema "
                "ya coincide."
            ),
        )
        parser.add_argument(
            "--record-applied-exclude-migration",
            dest="record_applied_exclude_migrations",
            action="append",
            default=[],
            metavar="APP.MIGRATION",
            help=(
                "Con --record-applied-all: no registrar esta migración. "
                "Repetir para varias."
            ),
        )
        parser.add_argument(
            "--record-applied-exclude-git-diff",
            dest="record_applied_exclude_git_diff",
            default=None,
            metavar="GIT_RANGE",
            help=(
                "Con --record-applied-all: excluye migraciones listadas por "
                "`git diff GIT_RANGE -- ewoa/**/migrations/*.py` (ej.: "
                "dev..fix/pasarela). Sin git en la imagen: usa lista embebida "
                "para dev..fix/pasarela."
            ),
        )
        parser.add_argument(
            "--record-applied-exclude-from-file",
            dest="record_applied_exclude_from_file",
            default=None,
            metavar="RUTA",
            help=(
                "Con --record-applied-all: una línea por migración APP.nombre "
                "(líneas # comentario). Útil cuando no hay git en el contenedor."
            ),
        )

    def _obtener_ids_empresas(self):
        """
        Obtiene los IDs de SuscriptorEmpresa desde la BD default (admin).
        """
        from ewoa.core.models.suscriptor import SuscriptorEmpresa

        return list(
            SuscriptorEmpresa.objects.using("default").values_list("id", flat=True)
        )

    @staticmethod
    def _is_missing_database_error(exc: BaseException) -> bool:
        """
        True si Postgres indica que la BD física (bd_schema) no existe.
        """
        if not isinstance(exc, OperationalError):
            return False
        msg = str(exc).lower()
        return "does not exist" in msg and "database" in msg

    @staticmethod
    def _is_connection_access_error(exc: BaseException) -> bool:
        """True si el fallo apunta a credenciales, pg_hba o requisitos SSL/cifrado.

        Estos errores ocurren antes de ejecutar migraciones y conviene omitir la empresa
        para que el proceso continúe con las demás.
        """
        if not isinstance(exc, OperationalError):
            return False
        msg = str(exc).lower()
        markers = (
            "password authentication failed",
            "authentication failed",
            "no pg_hba.conf entry",
            "no encryption",
            "sslmode",
            "ssl required",
            "requires ssl",
            "certificate verify failed",
        )
        return any(marker in msg for marker in markers)

    @staticmethod
    def _get_safe_db_debug_config(db_alias: str) -> dict:
        """
        Retorna solo datos seguros de la conexión (sin contraseña).
        """
        from django.conf import settings

        cfg = settings.DATABASES.get(db_alias) or {}
        options = cfg.get("OPTIONS") or {}
        return {
            "NAME": cfg.get("NAME") or "",
            "USER": cfg.get("USER") or "",
            "HOST": cfg.get("HOST") or "",
            "PORT": cfg.get("PORT") or "",
            "SSLMODE": options.get("sslmode") or "sin_definir",
        }

    def _warn_empresa_bd_inexistente(
        self, empresa_id: int, db_alias: str, exc: BaseException
    ):
        db_name = ""
        try:
            from django.conf import settings

            db_name = (settings.DATABASES.get(db_alias) or {}).get("NAME") or ""
        except Exception:  # noqa: BLE001
            pass
        detalle = f' "{db_name}"' if db_name else ""
        self.stderr.write(
            self.style.WARNING(
                f"Empresa {empresa_id} ({db_alias}): la base de datos{detalle} no existe "
                f"en Postgres; se omite y se continúa con las demás. ({exc})"
            )
        )

    def _warn_empresa_connection_error(
        self, empresa_id: int, db_alias: str, exc: BaseException
    ) -> None:
        safe_cfg = self._get_safe_db_debug_config(db_alias)
        self.stderr.write(
            self.style.WARNING(
                "Empresa "
                f"{empresa_id} ({db_alias}): no se pudo conectar a la BD de la empresa; "
                "se omite y se continúa con las demás. "
                f"host={safe_cfg['HOST']!r} port={safe_cfg['PORT']!r} "
                f"db={safe_cfg['NAME']!r} user={safe_cfg['USER']!r} "
                f"sslmode={safe_cfg['SSLMODE']!r}. Error: {exc}"
            )
        )

    def _log_resolved_db_config(
        self, empresa_id: int, db_alias: str, verbosity: int
    ) -> None:
        """
        Muestra la conexión resuelta que se usará, sin exponer el password.
        """
        if verbosity < 1:
            return
        safe_cfg = self._get_safe_db_debug_config(db_alias)
        self.stdout.write(
            "Conexión resuelta "
            f"empresa={empresa_id} alias={db_alias}: "
            f"host={safe_cfg['HOST']!r} port={safe_cfg['PORT']!r} "
            f"db={safe_cfg['NAME']!r} user={safe_cfg['USER']!r} "
            f"sslmode={safe_cfg['SSLMODE']!r}"
        )

    def _record_applied_specs(self, db_alias, specs, verbosity):
        """
        Marca migraciones como aplicadas en django_migrations sin pasar por migrate (ni
        su check de historial).
        """
        from django.db.migrations.loader import MigrationLoader
        from django.db.migrations.recorder import MigrationRecorder

        conn = connections[db_alias]
        loader = MigrationLoader(conn, replace_migrations=False)
        recorder = MigrationRecorder(conn)

        for spec in specs:
            part = spec.strip().split(".", 1)
            if len(part) != 2:
                raise CommandError(
                    f"Formato inválido en --record-applied (use APP.nombre_migracion): {spec!r}"
                )
            app_label, migration_name = part[0], part[1]
            try:
                loader.get_migration(app_label, migration_name)
            except KeyError as exc:
                raise CommandError(
                    f"No existe la migración en el código: {app_label}.{migration_name}"
                ) from exc
            key = (app_label, migration_name)
            applied = recorder.applied_migrations()
            # applied_migrations() es dict (app, name) -> stub en Django reciente, o set de tuplas en otros.
            ya_aplicada = key in applied
            if ya_aplicada:
                if verbosity >= 1:
                    self.stdout.write(
                        f"Ya constaba aplicada (omitido): {app_label}.{migration_name}"
                    )
                continue
            recorder.record_applied(app_label, migration_name)
            self.stdout.write(
                self.style.SUCCESS(
                    f"Registrada como aplicada en {db_alias}: {app_label}.{migration_name}"
                )
            )

    @staticmethod
    def _find_erp_web_back_root() -> Path:
        here = Path(__file__).resolve()
        for p in (here.parent, *here.parents):
            if (p / "manage.py").is_file():
                return p
        raise CommandError(
            "No se encontró manage.py hacia arriba desde migrate_empresa; "
            "no se puede usar --record-applied-exclude-git-diff."
        )

    @classmethod
    def _migration_specs_from_paths_text(cls, text: str) -> set[tuple[str, str]]:
        specs: set[tuple[str, str]] = set()
        for raw in (text or "").splitlines():
            line = raw.strip()
            if not line.endswith(".py"):
                continue
            path = Path(line)
            parts = path.parts
            if len(parts) < 3 or parts[0] != "ewoa":
                continue
            app_label = parts[1]
            stem = path.stem
            if stem == "__init__":
                continue
            specs.add((app_label, stem))
        return specs

    @classmethod
    def _migration_specs_from_file(cls, path_str: str) -> set[tuple[str, str]]:
        p = Path(path_str).expanduser()
        if not p.is_file():
            raise CommandError(
                f"--record-applied-exclude-from-file: no existe el archivo {path_str!r}"
            )
        specs: set[tuple[str, str]] = set()
        for raw in p.read_text(encoding="utf-8").splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            if "." not in line:
                raise CommandError(
                    f"--record-applied-exclude-from-file: línea inválida {line!r} "
                    "(use APP.nombre_migracion)"
                )
            app_l, name = line.split(".", 1)
            specs.add((app_l, name))
        return specs

    @classmethod
    def _migration_specs_from_git_diff(cls, git_range: str) -> set[tuple[str, str]]:
        rng = git_range.strip()
        root = cls._find_erp_web_back_root()
        if not (root / ".git").exists():
            raise CommandError(f"No hay .git en {root}; no se puede git diff {rng!r}.")
        cmd = [
            "git",
            "-C",
            str(root),
            "diff",
            rng,
            "--name-only",
            "--",
            "ewoa/**/migrations/*.py",
        ]
        try:
            out = subprocess.run(
                cmd,
                check=True,
                capture_output=True,
                text=True,
                timeout=120,
            )
        except (
            subprocess.CalledProcessError,
            OSError,
            subprocess.TimeoutExpired,
        ) as exc:
            err_text = ""
            if isinstance(exc, subprocess.CalledProcessError) and exc.stderr:
                err_text = (exc.stderr or "")[:300]
            raise CommandError(
                f"git diff falló para {rng!r}: {exc}"
                + (f" ({err_text})" if err_text else "")
            ) from exc
        return cls._migration_specs_from_paths_text(out.stdout or "")

    def _resolve_record_applied_exclude_git_diff(
        self,
        git_range: str,
        *,
        verbosity: int,
    ) -> set[tuple[str, str]]:
        rng = git_range.strip()
        try:
            return self._migration_specs_from_git_diff(rng)
        except CommandError:
            if rng not in RECORD_APPLIED_EXCLUDE_GIT_KNOWN_RANGES:
                raise
            if verbosity >= 1:
                self.stdout.write(
                    self.style.WARNING(
                        f"{rng!r}: git no disponible o diff falló; "
                        f"usando lista embebida ({len(RECORD_APPLIED_EXCLUDE_GIT_KNOWN_RANGES[rng])} "
                        "migraciones)."
                    )
                )
            return set(RECORD_APPLIED_EXCLUDE_GIT_KNOWN_RANGES[rng])

    @staticmethod
    def _collect_all_migration_keys() -> list[tuple[str, str]]:
        from django.db.migrations.loader import MigrationLoader

        conn = connections["default"]
        loader = MigrationLoader(conn, replace_migrations=False)
        keys: list[tuple[str, str]] = []
        seen: set[tuple[str, str]] = set()
        for leaf in loader.graph.leaf_nodes():
            for key in loader.graph.forwards_plan(leaf):
                if key in seen:
                    continue
                seen.add(key)
                keys.append(key)
        return keys

    def _record_applied_all_pending(
        self,
        db_alias: str,
        *,
        exclude_keys: set[tuple[str, str]],
        verbosity: int,
    ) -> int:
        from django.db.migrations.loader import MigrationLoader
        from django.db.migrations.recorder import MigrationRecorder

        conn = connections[db_alias]
        loader = MigrationLoader(conn, replace_migrations=False)
        recorder = MigrationRecorder(conn)
        applied = recorder.applied_migrations()
        n = 0
        for app_label, migration_name in self._collect_all_migration_keys():
            key = (app_label, migration_name)
            if key in exclude_keys:
                continue
            if key in applied:
                continue
            loader.get_migration(app_label, migration_name)
            recorder.record_applied(app_label, migration_name)
            n += 1
            if verbosity >= 1:
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Registrada como aplicada en {db_alias}: "
                        f"{app_label}.{migration_name}"
                    )
                )
        return n

    @staticmethod
    def _table_exists(db_alias: str, table_name: str) -> bool:
        with connections[db_alias].cursor() as cursor:
            cursor.execute(
                """
                SELECT EXISTS (
                    SELECT 1 FROM information_schema.tables
                    WHERE table_schema = current_schema()
                      AND table_name = %s
                )
                """,
                [table_name],
            )
            return bool(cursor.fetchone()[0])

    @staticmethod
    def _index_exists(db_alias: str, index_name: str) -> bool:
        with connections[db_alias].cursor() as cursor:
            cursor.execute(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM pg_class c
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = current_schema()
                      AND c.relkind IN ('i', 'I')
                      AND c.relname = %s
                )
                """,
                [index_name],
            )
            return bool(cursor.fetchone()[0])

    @staticmethod
    def _column_exists(db_alias: str, table_name: str, column_name: str) -> bool:
        with connections[db_alias].cursor() as cursor:
            cursor.execute(
                """
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND table_name = %s
                  AND column_name = %s
                LIMIT 1
                """,
                [table_name, column_name],
            )
            return cursor.fetchone() is not None

    def _drop_orphan_ddl_for_missing_tables(
        self,
        db_alias: str,
        table_names: list[str],
        *,
        verbosity: int,
    ) -> None:
        """
        Quita índices/secuencias huérfanos cuando falta la tabla CreateModel.
        """
        conn = connections[db_alias]
        qn = conn.ops.quote_name
        pending = {t.strip() for t in table_names if t and t.strip()}
        pending = {t for t in pending if not self._table_exists(db_alias, t)}
        if not pending:
            return
        dropped: list[str] = []
        with conn.cursor() as cursor:
            for table in sorted(pending):
                cursor.execute(f"DROP TABLE IF EXISTS {qn(table)} CASCADE")
                for relkind, label in (
                    ("i", "índice"),
                    ("I", "índice"),
                    ("S", "secuencia"),
                ):
                    cursor.execute(
                        """
                        SELECT c.relname
                        FROM pg_class c
                        JOIN pg_namespace n ON n.oid = c.relnamespace
                        WHERE n.nspname = current_schema()
                          AND c.relkind = %s
                          AND c.relname LIKE %s
                        """,
                        [relkind, f"{table}%"],
                    )
                    for (obj_name,) in cursor.fetchall():
                        if relkind == "S":
                            sql = f"DROP SEQUENCE IF EXISTS {qn(obj_name)} CASCADE"
                        else:
                            sql = f"DROP INDEX IF EXISTS {qn(obj_name)} CASCADE"
                        cursor.execute(sql)
                        dropped.append(f"{label} {obj_name}")
                cursor.execute(
                    """
                    SELECT typname FROM pg_type t
                    JOIN pg_namespace n ON n.oid = t.typnamespace
                    WHERE n.nspname = current_schema()
                      AND t.typname LIKE %s
                    """,
                    [f"{table}%"],
                )
                for (typ_name,) in cursor.fetchall():
                    cursor.execute(f"DROP TYPE IF EXISTS {qn(typ_name)} CASCADE")
                    dropped.append(f"tipo {typ_name}")
        if dropped and verbosity >= 1:
            self.stdout.write(
                self.style.WARNING(
                    f"{db_alias}: DDL huérfano eliminado antes de repair: "
                    f"{', '.join(dropped[:12])}"
                    f"{'…' if len(dropped) > 12 else ''}"
                )
            )

    @staticmethod
    def _parse_wrong_number_constraints_error(
        exc: BaseException,
    ) -> tuple[str, list[str]] | None:
        """
        ValueError de schema._delete_composed_index: "Found wrong number (N) of
        constraints for table_name(col1, col2, ...)".
        """
        match = re.search(
            r"Found wrong number \(\d+\) of constraints for "
            r"([a-zA-Z0-9_]+)\(([^)]+)\)",
            str(exc),
        )
        if not match:
            return None
        table = match.group(1).strip()
        fields = [f.strip() for f in match.group(2).split(",") if f.strip()]
        return table, fields

    def _repair_inventory_0006_productocodigobarra_constraints(
        self,
        db_alias: str,
        *,
        table: str,
        fields: list[str],
        verbosity: int,
    ) -> bool:
        """inventory.0006 quita unique_together (producto, codigo_barra) y pone unique
        en codigo_barra.

        Si el UNIQUE compuesto ya no está en PG, alter_unique_together falla con
        ValueError(0 constraints).
        """
        expected_table = "inp_producto_codigo_barra"
        expected_fields = ["producto_id", "codigo_barra"]
        if table != expected_table or fields != expected_fields:
            return False
        if not self._table_exists(db_alias, expected_table):
            return False
        conn = connections[db_alias]
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT codigo_barra, COUNT(*) AS c FROM inp_producto_codigo_barra GROUP
                BY codigo_barra HAVING COUNT(*) > 1 LIMIT 1.
                """
            )
            if cursor.fetchone() is not None:
                raise CommandError(
                    f"{db_alias}: no se puede aplicar inventory.0006: hay "
                    f"codigo_barra duplicados en {expected_table}; corregir datos."
                )
            cursor.execute(
                """
                SELECT c.conname, pg_get_constraintdef(c.oid) AS defn
                FROM pg_constraint c
                JOIN pg_class rel ON c.conrelid = rel.oid
                JOIN pg_namespace n ON rel.relnamespace = n.oid
                WHERE n.nspname = 'public'
                  AND rel.relname = %s
                  AND c.contype = 'u'
                """,
                [expected_table],
            )
            has_barra_only = False
            for conname, defn in cursor.fetchall():
                dlow = (defn or "").lower()
                if (
                    "unique" in dlow
                    and "producto_id" in dlow
                    and "codigo_barra" in dlow
                ):
                    if verbosity >= 1:
                        self.stdout.write(
                            self.style.WARNING(
                                f"Quitando UNIQUE compuesto {expected_table}."
                                f"{conname}..."
                            )
                        )
                    qn = conn.ops.quote_name
                    cursor.execute(
                        f"ALTER TABLE {qn(expected_table)} "
                        f"DROP CONSTRAINT IF EXISTS {qn(conname)}"
                    )
                elif re.match(
                    r"^\s*UNIQUE\s*\(\s*codigo_barra\s*\)\s*$",
                    (defn or "").strip(),
                    re.IGNORECASE,
                ):
                    has_barra_only = True
            if not has_barra_only:
                if verbosity >= 1:
                    self.stdout.write(
                        self.style.WARNING(
                            f"Añadiendo UNIQUE(codigo_barra) en {expected_table}..."
                        )
                    )
                cursor.execute(
                    """
                    ALTER TABLE inp_producto_codigo_barra ADD CONSTRAINT
                    inp_producto_codigo_barra_codigo_barra_uniq UNIQUE (codigo_barra)
                    """
                )
        self.stdout.write(
            self.style.WARNING(
                "inventory.0006: esquema alineado manualmente "
                "(unique compuesto / codigo_barra); registrando migración."
            )
        )
        mig_0006 = "inventory.0006_alter_productocodigobarra_unique_together_and_more"
        self._record_applied_specs(db_alias, [mig_0006], verbosity)
        return True

    def _try_repair_wrong_number_constraints(
        self,
        db_alias: str,
        exc: BaseException,
        *,
        verbosity: int,
    ) -> bool:
        parsed = self._parse_wrong_number_constraints_error(exc)
        if not parsed:
            return False
        table, fields = parsed
        return self._repair_inventory_0006_productocodigobarra_constraints(
            db_alias, table=table, fields=fields, verbosity=verbosity
        )

    def _get_state_model(self, state, app_label: str, model_ref: str):
        try:
            return state.apps.get_model(app_label, model_ref)
        except LookupError:
            key = (app_label, model_ref.lower())
            model_state = state.models.get(key)
            if model_state is None:
                raise
            return state.apps.get_model(app_label, model_state.name)

    def _users_0001_usuario_valor_es_esquema_post_0002(
        self, db_alias: str, table: str
    ) -> bool:
        """``users.0002`` quitó ``imprimir_marcado`` y añadió ``configuracion`` en
        ``ttp_usuario_valor``.

        Si la tabla ya refleja 0002+, no exigir columnas del ``CreateModel`` de 0001
        (evita falsos "falta imprimir_marcado").
        """
        if table != "ttp_usuario_valor":
            return False
        if not self._table_exists(db_alias, table):
            return False
        return self._column_exists(db_alias, table, "configuracion")

    def _missing_schema_for_migration(
        self,
        db_alias: str,
        loader,
        app_label: str,
        migration_name: str,
    ) -> list[str]:
        migration = loader.get_migration(app_label, migration_name)
        missing: list[str] = []
        state_after = loader.project_state([(app_label, migration_name)], at_end=True)
        for op in migration.operations:
            if isinstance(op, CreateModel):
                table = op.options.get("db_table") or f"{app_label}_{op.name_lower}"
                if self._is_swapped_away_auth_user_table(app_label, table):
                    continue
                if (
                    app_label == "users"
                    and migration_name == "0001_initial"
                    and self._users_0001_usuario_valor_es_esquema_post_0002(
                        db_alias, table
                    )
                ):
                    continue
                if not self._table_exists(db_alias, table):
                    missing.append(f"tabla {table}")
                    continue
                model = self._get_state_model(state_after, app_label, op.name)
                for field in model._meta.local_fields:
                    if not self._column_exists(db_alias, table, field.column):
                        missing.append(f"columna {table}.{field.column}")
            elif isinstance(op, AddField):
                model = self._get_state_model(state_after, app_label, op.model_name)
                table = model._meta.db_table
                field = model._meta.get_field(op.name)
                if isinstance(field, ManyToManyField):
                    m2m_table = field.remote_field.through._meta.db_table
                    if not self._table_exists(db_alias, m2m_table):
                        missing.append(f"tabla {m2m_table}")
                elif not self._column_exists(db_alias, table, field.column):
                    missing.append(f"columna {table}.{field.column}")
            elif isinstance(op, RenameIndex):
                if not self._index_exists(db_alias, op.new_name):
                    missing.append(f"índice {op.new_name}")
        return missing

    def _try_repair_renameindex_migration(
        self,
        db_alias: str,
        loader,
        app_label: str,
        migration_name: str,
        *,
        verbosity: int,
        no_input: bool,
    ) -> bool:
        migration = loader.get_migration(app_label, migration_name)
        rename_ops = [op for op in migration.operations if isinstance(op, RenameIndex)]
        if not rename_ops:
            return False
        self._reset_connection_after_migrate_failure(db_alias)
        conn = connections[db_alias]
        qn = conn.ops.quote_name
        for op in rename_ops:
            if self._index_exists(db_alias, op.new_name):
                continue
            if self._index_exists(db_alias, op.old_name):
                if verbosity >= 1:
                    self.stdout.write(
                        f"Renombrando índice {op.old_name} → {op.new_name} "
                        f"({app_label}.{migration_name})..."
                    )
                with conn.cursor() as cursor:
                    cursor.execute(
                        f"ALTER INDEX {qn(op.old_name)} RENAME TO {qn(op.new_name)}"
                    )
        state_after = loader.project_state([(app_label, migration_name)], at_end=True)
        with conn.schema_editor(atomic=False) as editor:
            for op in rename_ops:
                if self._index_exists(db_alias, op.new_name):
                    continue
                if self._index_exists(db_alias, op.old_name):
                    continue
                model = self._get_state_model(state_after, app_label, op.model_name)
                for index in model._meta.indexes:
                    if index.name == op.new_name:
                        if verbosity >= 1:
                            self.stdout.write(
                                f"Creando índice faltante {op.new_name} "
                                f"({app_label}.{migration_name})..."
                            )
                        try:
                            editor.add_index(model, index)
                        except ProgrammingError as exc:
                            if "already exists" not in str(exc).lower():
                                raise
        still = self._missing_schema_for_migration(
            db_alias, loader, app_label, migration_name
        )
        if still:
            return False
        if verbosity >= 1:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Repair RenameIndex OK {app_label}.{migration_name} en {db_alias}."
                )
            )
        self._record_applied_specs(
            db_alias, [f"{app_label}.{migration_name}"], verbosity
        )
        self._migrate_app_with_duplicate_repair(
            db_alias, app_label, verbosity=verbosity, no_input=no_input
        )
        return True

    def _migrate_app_with_duplicate_repair(
        self,
        db_alias: str,
        app_label: str,
        *,
        verbosity: int,
        no_input: bool,
    ) -> None:
        atomic_resets = 0
        while True:
            try:
                call_command(
                    "migrate",
                    app_label,
                    database=db_alias,
                    verbosity=verbosity,
                    no_input=no_input,
                )
                return
            except (ProgrammingError, InternalError) as exc:
                err = str(exc).lower()
                if "current transaction is aborted" in err:
                    self._reset_connection_after_migrate_failure(db_alias)
                    continue
                if "already exists" not in err:
                    raise
                self._reset_connection_after_migrate_failure(db_alias)
                self._handle_migration_duplicate_object(
                    db_alias,
                    app_label_filter=app_label,
                    verbosity=verbosity,
                    no_input=no_input,
                    from_repair_loop=True,
                )
            except TransactionManagementError as exc:
                if "atomic" not in str(exc).lower():
                    raise
                atomic_resets += 1
                if atomic_resets > 5:
                    raise
                self._reset_connection_after_migrate_failure(db_alias)

    def _apply_missing_addfields_for_migration(
        self,
        db_alias: str,
        loader,
        app_label: str,
        migration_name: str,
        verbosity: int,
    ) -> int:
        migration = loader.get_migration(app_label, migration_name)
        # Estado antes de esta migración; avanzar op a op (state_forwards) para que
        # cada AddField quede enlazado al modelo (.column); op.field suelto falla en
        # schema_editor.add_field.
        state = loader.project_state([(app_label, migration_name)], at_end=False)
        conn = connections[db_alias]
        self._reset_connection_after_migrate_failure(db_alias)
        applied = 0
        with conn.schema_editor(atomic=False) as editor:
            for op in migration.operations:
                if isinstance(op, AddField):
                    op.state_forwards(app_label, state)
                    model = self._get_state_model(state, app_label, op.model_name)
                    field = model._meta.get_field(op.name)
                    table = model._meta.db_table
                    if isinstance(field, ManyToManyField):
                        m2m_table = field.remote_field.through._meta.db_table
                        if self._table_exists(db_alias, m2m_table):
                            if verbosity >= 1:
                                self.stdout.write(
                                    f"Omitiendo AddField M2M {op.model_name}.{op.name} "
                                    f"({app_label}.{migration_name}): tabla {m2m_table} "
                                    f"ya existe."
                                )
                            continue
                    elif self._column_exists(db_alias, table, field.column):
                        continue
                    if verbosity >= 1:
                        if isinstance(field, ManyToManyField):
                            msg = f"tabla {m2m_table}"
                        else:
                            msg = f"{table}.{field.column}"
                        self.stdout.write(
                            f"Creando faltante {msg} ({app_label}.{migration_name})..."
                        )
                    editor.add_field(model, field)
                    applied += 1
                else:
                    op.state_forwards(app_label, state)
        return applied

    def _migration_has_partial_create_tables(
        self,
        db_alias: str,
        loader,
        app_label: str,
        migration_name: str,
    ) -> bool:
        migration = loader.get_migration(app_label, migration_name)
        tables = self._tables_created_by_migration(app_label, migration)
        if not tables:
            return False
        existing = [t for t in tables if self._table_exists(db_alias, t)]
        missing = [t for t in tables if not self._table_exists(db_alias, t)]
        return bool(existing and missing)

    def _apply_missing_createmodels_for_migration(
        self,
        db_alias: str,
        loader,
        app_label: str,
        migration_name: str,
        verbosity: int,
    ) -> int:
        """
        Crea solo tablas CreateModel faltantes sin re-correr toda la migración.
        """
        migration = loader.get_migration(app_label, migration_name)
        state = loader.project_state([(app_label, migration_name)], at_end=False)
        conn = connections[db_alias]
        self._reset_connection_after_migrate_failure(db_alias)
        created = 0
        with conn.schema_editor(atomic=False) as editor:
            for op in migration.operations:
                if isinstance(op, CreateModel):
                    op.state_forwards(app_label, state)
                    model = self._get_state_model(state, app_label, op.name)
                    table = model._meta.db_table
                    if self._table_exists(db_alias, table):
                        continue
                    if verbosity >= 1:
                        self.stdout.write(
                            f"Creando tabla faltante {table} "
                            f"({app_label}.{migration_name})..."
                        )
                    try:
                        editor.create_model(model)
                        created += 1
                    except ProgrammingError as exc:
                        if "already exists" not in str(exc).lower():
                            raise
                elif isinstance(op, AddField):
                    op.state_forwards(app_label, state)
                    model = self._get_state_model(state, app_label, op.model_name)
                    field = model._meta.get_field(op.name)
                    table = model._meta.db_table
                    if not self._table_exists(db_alias, table):
                        continue
                    if isinstance(field, ManyToManyField):
                        m2m_table = field.remote_field.through._meta.db_table
                        if self._table_exists(db_alias, m2m_table):
                            continue
                    elif self._column_exists(db_alias, table, field.column):
                        continue
                    if verbosity >= 1:
                        self.stdout.write(
                            f"Creando columna faltante {table}.{field.column} "
                            f"({app_label}.{migration_name})..."
                        )
                    try:
                        editor.add_field(model, field)
                    except ProgrammingError as exc:
                        if "already exists" not in str(exc).lower():
                            raise
                elif isinstance(op, AddIndex):
                    op.state_forwards(app_label, state)
                    model = self._get_state_model(state, app_label, op.model_name)
                    if not self._table_exists(db_alias, model._meta.db_table):
                        continue
                    try:
                        editor.add_index(model, op.index)
                    except ProgrammingError as exc:
                        if "already exists" not in str(exc).lower():
                            raise
                elif isinstance(op, AddConstraint):
                    op.state_forwards(app_label, state)
                    model = self._get_state_model(state, app_label, op.model_name)
                    if not self._table_exists(db_alias, model._meta.db_table):
                        continue
                    try:
                        editor.add_constraint(model, op.constraint)
                    except ProgrammingError as exc:
                        if "already exists" not in str(exc).lower():
                            raise
                else:
                    op.state_forwards(app_label, state)
        return created

    def _try_partial_createmodel_repair(
        self,
        db_alias: str,
        loader,
        app_label: str,
        migration_name: str,
        *,
        recorder,
        verbosity: int,
        no_input: bool,
    ) -> bool:
        self._reset_connection_after_migrate_failure(db_alias)
        if not self._migration_has_partial_create_tables(
            db_alias, loader, app_label, migration_name
        ):
            return False
        self.stdout.write(
            self.style.WARNING(
                f"Repair parcial {app_label}.{migration_name} en {db_alias}: "
                f"tablas a medias (sin desmarcar ni re-aplicar 0001 entero)."
            )
        )
        self._apply_missing_createmodels_for_migration(
            db_alias, loader, app_label, migration_name, verbosity
        )
        self._apply_missing_addfields_for_migration(
            db_alias, loader, app_label, migration_name, verbosity
        )
        still = self._missing_schema_for_migration(
            db_alias, loader, app_label, migration_name
        )
        if still:
            raise CommandError(
                f"{app_label}.{migration_name} en {db_alias}: esquema incompleto "
                f"tras repair parcial: {', '.join(still)}"
            )
        applied = set(recorder.applied_migrations())
        if (app_label, migration_name) not in applied:
            self._record_applied_specs(
                db_alias, [f"{app_label}.{migration_name}"], verbosity
            )
        self._migrate_app_with_duplicate_repair(
            db_alias, app_label, verbosity=verbosity, no_input=no_input
        )
        return True

    def _resolve_pending_migration_from_plan(
        self, db_alias: str, app_label_filter: str | None
    ):
        conn = connections[db_alias]
        executor = MigrationExecutor(conn)
        loader = executor.loader
        if app_label_filter:
            targets = [
                key for key in loader.graph.leaf_nodes() if key[0] == app_label_filter
            ]
        else:
            targets = list(loader.graph.leaf_nodes())
        plan = executor.migration_plan(targets or loader.graph.leaf_nodes())
        if not plan:
            return None, loader
        migration = plan[0][0]
        return migration, loader

    def _handle_migration_duplicate_object(
        self,
        db_alias: str,
        *,
        app_label_filter: str | None,
        verbosity: int,
        no_input: bool = True,
        from_repair_loop: bool = False,
    ) -> None:
        from django.db.migrations.recorder import MigrationRecorder

        self._reset_connection_after_migrate_failure(db_alias)
        pending, loader = self._resolve_pending_migration_from_plan(
            db_alias, app_label_filter
        )
        if pending is None:
            raise CommandError(
                f"Objeto duplicado en {db_alias} pero no hay migraciones pendientes."
            )
        mig_app, mig_name = pending.app_label, pending.name
        self._apply_missing_addfields_for_migration(
            db_alias, loader, mig_app, mig_name, verbosity
        )
        missing = self._missing_schema_for_migration(
            db_alias, loader, mig_app, mig_name
        )
        if missing:
            create_model_tables = []
            for item in missing:
                if item.startswith("tabla "):
                    create_model_tables.append(item.removeprefix("tabla ").strip())
            if create_model_tables:
                conn = connections[db_alias]
                recorder = MigrationRecorder(conn)
                if self._try_partial_createmodel_repair(
                    db_alias,
                    loader,
                    mig_app,
                    mig_name,
                    recorder=recorder,
                    verbosity=verbosity,
                    no_input=no_input,
                ):
                    return
                self._reset_connection_after_migrate_failure(db_alias)
                self._drop_orphan_ddl_for_missing_tables(
                    db_alias, create_model_tables, verbosity=verbosity
                )
                if from_repair_loop:
                    self.stdout.write(
                        self.style.WARNING(
                            f"Reintento {mig_app}.{mig_name} en {db_alias} tras "
                            f"limpiar DDL huérfano..."
                        )
                    )
                    try:
                        call_command(
                            "migrate",
                            mig_app,
                            database=db_alias,
                            verbosity=verbosity,
                            no_input=no_input,
                        )
                    except ProgrammingError as exc:
                        if "already exists" in str(exc).lower() and (
                            self._try_partial_createmodel_repair(
                                db_alias,
                                loader,
                                mig_app,
                                mig_name,
                                recorder=recorder,
                                verbosity=verbosity,
                                no_input=no_input,
                            )
                        ):
                            return
                        raise CommandError(
                            f"{mig_app}.{mig_name} en {db_alias}: migrate falló "
                            f"tras limpiar huérfanos ({', '.join(create_model_tables)}). "
                            f"{exc}"
                        ) from exc
                    still = self._missing_schema_for_migration(
                        db_alias, loader, mig_app, mig_name
                    )
                    if still:
                        raise CommandError(
                            f"{mig_app}.{mig_name} en {db_alias}: esquema "
                            f"incompleto tras repair: {', '.join(still)}"
                        )
                    self._record_applied_specs(
                        db_alias, [f"{mig_app}.{mig_name}"], verbosity
                    )
                    return
                self.stdout.write(
                    self.style.WARNING(
                        f"Duplicado en BD pero faltan tablas de CreateModel para "
                        f"{mig_app}.{mig_name} ({', '.join(create_model_tables)}); "
                        f"reparando esa migración..."
                    )
                )
                self._execute_repair_migration(
                    db_alias,
                    mig_app,
                    mig_name,
                    create_model_tables,
                    loader=loader,
                    recorder=recorder,
                    verbosity=verbosity,
                    no_input=no_input,
                    skip_prerequisites=True,
                )
                return
            if any(item.startswith("índice ") for item in missing):
                if self._try_repair_renameindex_migration(
                    db_alias,
                    loader,
                    mig_app,
                    mig_name,
                    verbosity=verbosity,
                    no_input=no_input,
                ):
                    return
            raise CommandError(
                f"{mig_app}.{mig_name} en {db_alias}: duplicado en BD pero esquema "
                f"incompleto ({', '.join(missing)}). Use --reapply-migration "
                f"{mig_app}.{mig_name} o --fix-contabilidad-ia-block."
            )
        self.stdout.write(
            self.style.WARNING(
                f"Esquema OK para {mig_app}.{mig_name}; registrando como aplicada."
            )
        )
        self._record_applied_specs(db_alias, [f"{mig_app}.{mig_name}"], verbosity)

    def _verify_contabilidad_ia_block(
        self,
        db_alias: str,
        *,
        verbosity: int,
        fix: bool,
    ) -> bool:
        from django.db.migrations.loader import MigrationLoader

        conn = connections[db_alias]
        loader = MigrationLoader(conn, replace_migrations=False)
        ok = True
        for spec in CONTABILIDAD_IA_BLOCK_MIGRATIONS:
            app_label, migration_name = self._parse_migration_spec(spec)
            if fix:
                self._apply_missing_addfields_for_migration(
                    db_alias,
                    loader,
                    app_label,
                    migration_name,
                    verbosity,
                )
            missing = self._missing_schema_for_migration(
                db_alias, loader, app_label, migration_name
            )
            if missing:
                ok = False
                self.stdout.write(
                    self.style.ERROR(f"{db_alias} {spec}: falta {', '.join(missing)}")
                )
            elif verbosity >= 1:
                self.stdout.write(f"{db_alias} {spec}: esquema OK")
        return ok

    def _parse_repair_spec(self, spec: str) -> tuple[str, str, str]:
        part = spec.strip().split(":", 1)
        if len(part) != 2 or "." not in part[1]:
            raise CommandError(
                f"Formato inválido en --repair (use TABLA:APP.nombre_migracion): {spec!r}"
            )
        table_name, mig_spec = part[0].strip(), part[1].strip()
        app_label, migration_name = mig_spec.split(".", 1)
        if not table_name or not app_label or not migration_name:
            raise CommandError(
                f"Formato inválido en --repair (use TABLA:APP.nombre_migracion): {spec!r}"
            )
        return table_name, app_label, migration_name

    @staticmethod
    def _parse_migration_spec(spec: str) -> tuple[str, str]:
        part = spec.strip().split(".", 1)
        if len(part) != 2 or not part[0] or not part[1]:
            raise CommandError(f"Formato inválido (use APP.nombre_migracion): {spec!r}")
        return part[0], part[1]

    @staticmethod
    def _is_swapped_away_auth_user_table(app_label: str, table: str) -> bool:
        """
        auth.User en contrib no se crea si AUTH_USER_MODEL es otro modelo.
        """
        if app_label != "auth" or table != "auth_user":
            return False
        return getattr(settings, "AUTH_USER_MODEL", "auth.User") != "auth.User"

    @classmethod
    def _tables_created_by_migration(cls, app_label: str, migration) -> list[str]:
        tables: list[str] = []
        for op in migration.operations:
            if isinstance(op, CreateModel):
                table = op.options.get("db_table")
                if not table:
                    table = f"{app_label}_{op.name_lower}"
                if cls._is_swapped_away_auth_user_table(app_label, table):
                    continue
                tables.append(table)
        return tables

    @staticmethod
    def _parse_missing_relation(exc: BaseException) -> str | None:
        s = str(exc).lower()
        # Error de columna: "column \"x\" of relation \"y\" does not exist"
        # — no confundir con relación/tabla inexistente.
        if 'column "' in s and ' of relation "' in s:
            return None
        match = re.search(r'relation "([^"]+)" does not exist', s)
        return match.group(1) if match else None

    def _find_migration_creating_table(
        self, loader, table_name: str
    ) -> tuple[str, str] | None:
        for (app, name), mig in loader.disk_migrations.items():
            if table_name in self._tables_created_by_migration(app, mig):
                return app, name
        return None

    def _try_repair_removefield_only_migration_column_gone(
        self,
        db_alias: str,
        exc: BaseException,
        *,
        app_label_filter: str | None,
        verbosity: int,
    ) -> bool:
        """
        Si migrate falla en RemoveField porque la columna ya no existe (BD a medias), y
        la migración pendiente solo tiene RemoveField: DROP IF EXISTS para todas y
        registrar aplicada.
        """
        err_low = str(exc).lower()
        if "does not exist" not in err_low:
            return False
        if 'column "' not in err_low or ' of relation "' not in err_low:
            return False
        pending, loader = self._resolve_pending_migration_from_plan(
            db_alias, app_label_filter
        )
        if pending is None:
            return False
        app_l, mig_name = pending.app_label, pending.name
        mig = loader.get_migration(app_l, mig_name)
        if not mig.operations:
            return False
        if not all(isinstance(op, RemoveField) for op in mig.operations):
            return False
        state = loader.project_state([(app_l, mig_name)], at_end=False)
        conn = connections[db_alias]
        if conn.connection is not None:
            if conn.in_atomic_block:
                conn.close()
            else:
                try:
                    conn.rollback()
                except (InterfaceError, OperationalError):
                    conn.close()
        conn.ensure_connection()
        qn = conn.ops.quote_name
        with conn.cursor() as cursor:
            for op in mig.operations:
                model = self._get_state_model(state, app_l, op.model_name)
                field = model._meta.get_field(op.name)
                tbl = model._meta.db_table
                col = field.column
                sql = f"ALTER TABLE {qn(tbl)} " f"DROP COLUMN IF EXISTS {qn(col)}"
                if verbosity >= 1:
                    self.stdout.write(
                        self.style.WARNING(
                            f"Alineando RemoveField ({app_l}.{mig_name}): {sql}"
                        )
                    )
                cursor.execute(sql)
                op.state_forwards(app_l, state)
        self.stdout.write(
            self.style.WARNING(
                f"{app_l}.{mig_name}: columnas ya ausentes o eliminadas con IF EXISTS; "
                f"registrando migración."
            )
        )
        self._record_applied_specs(db_alias, [f"{app_l}.{mig_name}"], verbosity)
        return True

    def _reset_connection_after_migrate_failure(self, db_alias: str) -> None:
        conn = connections[db_alias]
        for _ in range(64):
            if not conn.in_atomic_block:
                break
            try:
                conn.set_rollback(True)
                conn.rollback()
            except (InterfaceError, OperationalError):
                conn.close()
                break
        if conn.connection is not None:
            try:
                conn.rollback()
            except (InterfaceError, OperationalError):
                pass
        conn.close()
        conn.ensure_connection()

    @staticmethod
    def _str_exception_chain(exc: BaseException) -> str:
        parts: list[str] = []
        seen: set[int] = set()
        e: BaseException | None = exc
        while e is not None and id(e) not in seen:
            seen.add(id(e))
            parts.append(str(e).lower())
            e = e.__cause__ or e.__context__
        return "\n".join(parts)

    def _try_repair_inventory_0017_request_uuid_duplicates(
        self,
        db_alias: str,
        exc: BaseException,
        *,
        verbosity: int,
    ) -> bool:
        """inventory.0017 (request_uuid UNIQUE en FaclatamPeticion): duplicados rompen
        create index.

        No usar el primer nodo del plan de migrate: con
        ``migrate`` global el primero puede ser otra app y fallaría el match.
        """
        err = self._str_exception_chain(exc)
        idx_key = "inventory_faclatampeticion_request_uuid"
        if idx_key not in err and "request_uuid" not in err:
            return False
        if (
            "duplicate" not in err
            and "unique" not in err
            and "duplicated" not in err
            and "uniqueviolation" not in err
        ):
            return False
        table = "inventory_faclatampeticion"
        # Tras fallo de migrate la conexión suele estar en transacción
        # abortada: information_schema falla si no reseteamos antes.
        self._reset_connection_after_migrate_failure(db_alias)
        if not self._table_exists(db_alias, table):
            return False
        if not self._column_exists(db_alias, table, "request_uuid"):
            return False
        conn = connections[db_alias]
        qn = conn.ops.quote_name
        with transaction.atomic(using=db_alias):
            with conn.cursor() as cursor:
                cursor.execute(
                    f"""
                    WITH ranked AS (
                        SELECT {qn("id")} AS iid,
                               ROW_NUMBER() OVER (
                                   PARTITION BY {qn("request_uuid")}
                                   ORDER BY {qn("id")}
                               ) AS rn
                        FROM {qn(table)}
                        WHERE {qn("request_uuid")} IS NOT NULL
                    )
                    UPDATE {qn(table)} t
                    SET {qn("request_uuid")} = gen_random_uuid()
                    FROM ranked r
                    WHERE t.{qn("id")} = r.iid AND r.rn > 1
                    """
                )
                nfix = cursor.rowcount
        if verbosity >= 1:
            self.stdout.write(
                self.style.WARNING(
                    f"{db_alias}: {table}.request_uuid duplicados "
                    f"corregidos ({nfix} filas)."
                )
            )
        return True

    def _try_repair_missing_relation_from_migrate_error(
        self,
        db_alias: str,
        exc: ProgrammingError,
        *,
        verbosity: int,
        no_input: bool,
    ) -> bool:
        """
        Repara CreateModel si ``migrate`` falla por relación inexistente.
        """
        if not (missing := self._parse_missing_relation(exc)):
            return False
        from django.db.migrations.loader import MigrationLoader
        from django.db.migrations.recorder import MigrationRecorder

        # Tras un SQL fallido Postgres deja la transacción abortada; consultar
        # django_migrations falla con InFailedSqlTransaction.
        # ``migrate`` corre dentro de atomic(): ``rollback()`` dispara
        # TransactionManagementError; en ese caso solo cerramos y reabrimos.
        self._reset_connection_after_migrate_failure(db_alias)
        conn = connections[db_alias]
        loader = MigrationLoader(conn, replace_migrations=False)
        prereq = self._find_migration_creating_table(loader, missing)
        if not prereq:
            raise CommandError(
                f"Falta la relación {missing!r} pero no hay migración "
                f"que la cree. Error: {exc}"
            ) from exc
        app, name = prereq
        mig = loader.get_migration(app, name)
        tables = self._tables_created_by_migration(app, mig) or [missing]
        self.stdout.write(
            self.style.WARNING(
                f"Migrate falló: {missing} no existe; reparando {app}.{name}..."
            )
        )
        self._execute_repair_migration(
            db_alias,
            app,
            name,
            tables,
            loader=loader,
            recorder=MigrationRecorder(conn),
            verbosity=verbosity,
            no_input=no_input,
            skip_prerequisites=True,
        )
        return True

    def _collect_migration_ancestor_keys(
        self, loader, app_label: str, migration_name: str
    ) -> set[tuple[str, str]]:
        try:
            migration = loader.get_migration(app_label, migration_name)
        except KeyError:
            return set()
        seen: set[tuple[str, str]] = set()
        queue: deque[tuple[str, str]] = deque()
        for dep in migration.dependencies:
            if isinstance(dep, tuple):
                queue.append(dep)
        while queue:
            key = queue.popleft()
            if key in seen:
                continue
            seen.add(key)
            try:
                dep_mig = loader.get_migration(key[0], key[1])
            except KeyError:
                continue
            for dep in dep_mig.dependencies:
                if isinstance(dep, tuple):
                    queue.append(dep)
        return seen

    def _ordered_ancestor_keys(
        self, db_alias: str, loader, app_label: str, migration_name: str
    ) -> list[tuple[str, str]]:
        ancestor_keys = self._collect_migration_ancestor_keys(
            loader, app_label, migration_name
        )
        ordered: list[tuple[str, str]] = []
        for migration in self._iter_applied_migrations_forward(db_alias):
            key = (migration.app_label, migration.name)
            if key in ancestor_keys:
                ordered.append(key)
        return ordered

    def _repair_prerequisites(
        self,
        db_alias: str,
        app_label: str,
        migration_name: str,
        *,
        loader,
        recorder,
        verbosity: int,
        no_input: bool,
        depth: int,
    ) -> None:
        applied = set(recorder.applied_migrations())
        for dep_app, dep_name in self._ordered_ancestor_keys(
            db_alias, loader, app_label, migration_name
        ):
            if dep_app != app_label:
                continue
            if (dep_app, dep_name) not in applied:
                continue
            dep_mig = loader.get_migration(dep_app, dep_name)
            tables = self._tables_created_by_migration(dep_app, dep_mig)
            if not tables:
                continue
            missing = [t for t in tables if not self._table_exists(db_alias, t)]
            if missing:
                if verbosity >= 1:
                    self.stdout.write(
                        f"Prerequisito {dep_app}.{dep_name}: faltan {', '.join(missing)}"
                    )
                self._execute_repair_migration(
                    db_alias,
                    dep_app,
                    dep_name,
                    tables,
                    loader=loader,
                    recorder=recorder,
                    verbosity=verbosity,
                    no_input=no_input,
                    skip_prerequisites=True,
                    depth=depth,
                )

    def _iter_applied_migrations_forward(self, db_alias: str):
        """Migraciones aplicadas en orden topológico (dependencias primero).

        Usa el grafo completo hacia las hojas, no migration_plan() (que solo devuelve
        migraciones pendientes y omite las ya aplicadas).
        """
        from django.db.migrations.loader import MigrationLoader
        from django.db.migrations.recorder import MigrationRecorder

        conn = connections[db_alias]
        loader = MigrationLoader(conn, replace_migrations=False)
        recorder = MigrationRecorder(conn)
        applied = set(recorder.applied_migrations())

        ordered_keys: list[tuple[str, str]] = []
        seen: set[tuple[str, str]] = set()
        for leaf in loader.graph.leaf_nodes():
            for key in loader.graph.forwards_plan(leaf):
                if key not in seen:
                    seen.add(key)
                    ordered_keys.append(key)

        for app_label, migration_name in ordered_keys:
            if (app_label, migration_name) not in applied:
                continue
            yield loader.get_migration(app_label, migration_name)

    def _migration_needs_repair(
        self,
        loader,
        applied: set[tuple[str, str]],
        app_label: str,
        migration_name: str,
        missing_tables: list[str],
    ) -> bool:
        key = (app_label, migration_name)
        if key in applied:
            return True
        for other in applied:
            if other[0] != app_label or other == key:
                continue
            try:
                if key in loader.graph.forwards_plan(other):
                    return True
            except (KeyError, NodeNotFoundError):
                # Migración huérfana en django_migrations (aplicada pero no en el código)
                return True
        return False

    def _find_migrations_needing_repair(
        self,
        db_alias: str,
        *,
        app_label_filter: str | None = None,
    ) -> list[tuple[str, str, list[str], list[str]]]:
        """Retorna (app, nombre_migración, tablas_esperadas, tablas_faltantes).

        Detecta migraciones cuyo CreateModel no está en Postgres y:
        - la migración figura aplicada, o
        - hay migraciones posteriores de la misma app aplicadas (historial roto).
        """
        from django.db.migrations.loader import MigrationLoader
        from django.db.migrations.recorder import MigrationRecorder

        conn = connections[db_alias]
        loader = MigrationLoader(conn, replace_migrations=False)
        recorder = MigrationRecorder(conn)
        applied = set(recorder.applied_migrations())

        broken: list[tuple[str, str, list[str], list[str]]] = []
        seen: set[tuple[str, str]] = set()
        ordered_keys: list[tuple[str, str]] = []
        key_seen: set[tuple[str, str]] = set()
        for leaf in loader.graph.leaf_nodes():
            for key in loader.graph.forwards_plan(leaf):
                if key not in key_seen:
                    key_seen.add(key)
                    ordered_keys.append(key)

        for app_label, migration_name in ordered_keys:
            if app_label_filter and app_label != app_label_filter:
                continue
            if (app_label, migration_name) in seen:
                continue
            migration = loader.get_migration(app_label, migration_name)
            tables = self._tables_created_by_migration(app_label, migration)
            if not tables:
                continue
            missing = [t for t in tables if not self._table_exists(db_alias, t)]
            if not missing:
                continue
            if self._migration_needs_repair(
                loader, applied, app_label, migration_name, missing
            ):
                seen.add((app_label, migration_name))
                broken.append((app_label, migration_name, tables, missing))
        return broken

    def _repair_scan(
        self,
        db_alias: str,
        *,
        app_label_filter: str | None,
        dry_run: bool,
        verbosity: int,
        no_input: bool,
    ) -> None:
        from django.db.migrations.loader import MigrationLoader
        from django.db.migrations.recorder import MigrationRecorder

        broken = self._find_migrations_needing_repair(
            db_alias, app_label_filter=app_label_filter
        )
        if not broken:
            if verbosity >= 1:
                scope = f" (app={app_label_filter})" if app_label_filter else ""
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Repair-scan{scope}: sin problemas en {db_alias}"
                    )
                )
            return

        for app_label, migration_name, _tables, missing in broken:
            self.stdout.write(
                self.style.WARNING(
                    f"Repair-scan {db_alias}: {app_label}.{migration_name} "
                    f"aplicada pero faltan tablas: {', '.join(missing)}"
                )
            )

        if dry_run:
            self.stdout.write("Repair-scan dry-run: no se modificó nada.")
            return

        conn = connections[db_alias]
        loader = MigrationLoader(conn, replace_migrations=False)
        recorder = MigrationRecorder(conn)
        for app_label, migration_name, tables, _missing in broken:
            self._execute_repair_migration(
                db_alias,
                app_label,
                migration_name,
                tables,
                loader=loader,
                recorder=recorder,
                verbosity=verbosity,
                no_input=no_input,
            )

    @staticmethod
    def _migrate_after_verify(options: dict) -> bool:
        """False = solo verificación (± fix columnas), no migrate al final."""
        if not options.get("verify_contabilidad_ia_block"):
            return True
        other = (
            options.get("repair_scan")
            or options.get("repair_scan_dry_run")
            or options.get("repair_specs")
            or options.get("repair_migration_specs")
            or options.get("reapply_migrations")
            or options.get("only_migrations")
            or options.get("fake_migrations")
            or options.get("fake_initial")
            or options.get("record_applied_migrations")
            or options.get("record_applied_all")
        )
        return bool(other)

    @staticmethod
    def _should_skip_migrate_after_dry_run(options: dict) -> bool:
        """
        Dry-run solo: listar problemas sin corregir ni lanzar migrate al final.
        """
        if not options.get("repair_scan_dry_run") or options.get("repair_scan"):
            return False
        if options.get("verify_contabilidad_ia_block") and not options.get(
            "fix_contabilidad_ia_block"
        ):
            if not (
                options.get("record_applied_migrations")
                or options.get("record_applied_all")
                or options.get("repair_specs")
                or options.get("repair_migration_specs")
                or options.get("reapply_migrations")
                or options.get("only_migrations")
                or options.get("fake_migrations")
                or options.get("fake_initial")
            ):
                return True
        return not (
            options.get("record_applied_migrations")
            or options.get("record_applied_all")
            or options.get("repair_specs")
            or options.get("repair_migration_specs")
            or options.get("reapply_migrations")
            or options.get("only_migrations")
            or options.get("fake_migrations")
            or options.get("fake_initial")
        )

    def _unapply_migration_cascade_for_repair(
        self,
        loader,
        recorder,
        app_label: str,
        migration_name: str,
    ) -> None:
        """
        Desmarca la migración y las posteriores de la misma app (evita historial
        inconsistente).
        """
        applied = set(recorder.applied_migrations())
        key = (app_label, migration_name)
        if key not in applied:
            return

        ordered_keys: list[tuple[str, str]] = []
        seen: set[tuple[str, str]] = set()
        for leaf in loader.graph.leaf_nodes():
            for mig_key in loader.graph.forwards_plan(leaf):
                if mig_key[0] != app_label or mig_key in seen:
                    continue
                seen.add(mig_key)
                ordered_keys.append(mig_key)

        for mig_key in applied:
            if mig_key[0] == app_label and mig_key not in seen:
                ordered_keys.append(mig_key)

        if key not in ordered_keys:
            to_unapply = [key]
        else:
            start = ordered_keys.index(key)
            to_unapply = [k for k in ordered_keys[start:] if k in applied]

        for mig_key in reversed(to_unapply):
            recorder.record_unapplied(mig_key[0], mig_key[1])
            self.stdout.write(
                f"Desmarcada en django_migrations: {mig_key[0]}.{mig_key[1]}"
            )

    def _unapply_applied_descendants_without_migration(
        self,
        db_alias: str,
        loader,
        recorder,
        app_label: str,
        migration_name: str,
    ) -> None:
        """Objetivo no aplicada pero sí migraciones posteriores que la requieren:

        desmarca la descendiente más antigua y las siguientes de la misma app.
        """
        applied = set(recorder.applied_migrations())
        target = (app_label, migration_name)
        if target in applied:
            return
        descendant_keys: set[tuple[str, str]] = set()
        for mig_key in applied:
            if mig_key[0] != app_label:
                continue
            ancestors = self._collect_migration_ancestor_keys(
                loader, mig_key[0], mig_key[1]
            )
            if target in ancestors:
                descendant_keys.add(mig_key)
        if not descendant_keys:
            return
        earliest: tuple[str, str] | None = None
        for migration in self._iter_applied_migrations_forward(db_alias):
            mig_key = (migration.app_label, migration.name)
            if mig_key in descendant_keys:
                earliest = mig_key
                break
        if earliest is None:
            return
        self.stdout.write(
            self.style.WARNING(
                f"Historial inconsistente: {app_label}.{migration_name} no aplicada "
                f"pero sí {earliest[0]}.{earliest[1]}; desmarcando en cascada."
            )
        )
        self._unapply_migration_cascade_for_repair(
            loader, recorder, earliest[0], earliest[1]
        )

    def _execute_repair_migration(
        self,
        db_alias: str,
        app_label: str,
        migration_name: str,
        check_tables: list[str],
        *,
        loader,
        recorder,
        verbosity: int,
        no_input: bool,
        skip_prerequisites: bool = False,
        depth: int = 0,
    ) -> None:
        if depth > 25:
            raise CommandError(
                "Demasiados reintentos de repair (¿dependencias circulares o tablas huérfanas?)"
            )

        if not skip_prerequisites:
            self._repair_prerequisites(
                db_alias,
                app_label,
                migration_name,
                loader=loader,
                recorder=recorder,
                verbosity=verbosity,
                no_input=no_input,
                depth=depth + 1,
            )

        missing = [t for t in check_tables if not self._table_exists(db_alias, t)]
        if not missing:
            if verbosity >= 1:
                self.stdout.write(
                    f"Repair omitido (tablas OK en {app_label}.{migration_name}): "
                    f"{', '.join(check_tables)}"
                )
            return

        self.stdout.write(
            self.style.WARNING(
                f"Tablas ausentes en {db_alias} para {app_label}.{migration_name}: "
                f"{', '.join(missing)}"
            )
        )
        if self._try_partial_createmodel_repair(
            db_alias,
            loader,
            app_label,
            migration_name,
            recorder=recorder,
            verbosity=verbosity,
            no_input=no_input,
        ):
            still_missing = [
                t for t in check_tables if not self._table_exists(db_alias, t)
            ]
            if still_missing:
                raise CommandError(
                    f"Tras repair parcial, siguen faltando en {db_alias}: "
                    f"{', '.join(still_missing)}"
                )
            self.stdout.write(
                self.style.SUCCESS(
                    f"Repair OK {app_label}.{migration_name}: "
                    f"{', '.join(check_tables)}"
                )
            )
            return

        self._reset_connection_after_migrate_failure(db_alias)
        self._drop_orphan_ddl_for_missing_tables(db_alias, missing, verbosity=verbosity)

        if (app_label, migration_name) in recorder.applied_migrations():
            self._unapply_migration_cascade_for_repair(
                loader, recorder, app_label, migration_name
            )
        else:
            self._unapply_applied_descendants_without_migration(
                db_alias,
                loader,
                recorder,
                app_label,
                migration_name,
            )

        self.stdout.write(
            f"Ejecutando migraciones de {app_label} en {db_alias} (repair)..."
        )
        while True:
            try:
                call_command(
                    "migrate",
                    app_label,
                    database=db_alias,
                    verbosity=verbosity,
                    no_input=no_input,
                )
                break
            except InconsistentMigrationHistory as exc:
                match = re.search(
                    r"Migration (\S+) is applied before its dependency (\S+) on database",
                    str(exc),
                )
                if not match:
                    raise
                self._unapply_applied_descendants_without_migration(
                    db_alias,
                    loader,
                    recorder,
                    app_label,
                    migration_name,
                )
                child_app, child_name = match.group(1).split(".", 1)
                if (child_app, child_name) in recorder.applied_migrations():
                    self._unapply_migration_cascade_for_repair(
                        loader, recorder, child_app, child_name
                    )
                continue
            except ProgrammingError as exc:
                err_msg = str(exc).lower()
                if "already exists" in err_msg:
                    self._handle_migration_duplicate_object(
                        db_alias,
                        app_label_filter=app_label,
                        verbosity=verbosity,
                        no_input=no_input,
                        from_repair_loop=True,
                    )
                    continue
                if self._try_repair_removefield_only_migration_column_gone(
                    db_alias,
                    exc,
                    app_label_filter=app_label,
                    verbosity=verbosity,
                ):
                    continue
                missing_table = self._parse_missing_relation(exc)
                if not missing_table:
                    raise
                prereq = self._find_migration_creating_table(loader, missing_table)
                if not prereq:
                    raise CommandError(
                        f"Falta la tabla {missing_table} pero no se encontró migración que la cree. "
                        f"Error original: {exc}"
                    ) from exc
                prereq_app, prereq_name = prereq
                self.stdout.write(
                    self.style.WARNING(
                        f"Migrate falló por tabla {missing_table}; reparando prerequisito "
                        f"{prereq_app}.{prereq_name}..."
                    )
                )
                prereq_mig = loader.get_migration(prereq_app, prereq_name)
                prereq_tables = self._tables_created_by_migration(
                    prereq_app, prereq_mig
                )
                self._execute_repair_migration(
                    db_alias,
                    prereq_app,
                    prereq_name,
                    prereq_tables or [missing_table],
                    loader=loader,
                    recorder=recorder,
                    verbosity=verbosity,
                    no_input=no_input,
                    skip_prerequisites=True,
                    depth=depth + 1,
                )
            except IntegrityError as exc:
                if self._try_repair_inventory_0017_request_uuid_duplicates(
                    db_alias,
                    exc,
                    verbosity=verbosity,
                ):
                    continue
                raise
            except ValueError as exc:
                if self._try_repair_wrong_number_constraints(
                    db_alias, exc, verbosity=verbosity
                ):
                    continue
                raise

        still_missing = [t for t in check_tables if not self._table_exists(db_alias, t)]
        if still_missing:
            raise CommandError(
                f"Tras repair, siguen faltando en {db_alias}: {', '.join(still_missing)}"
            )
        self.stdout.write(
            self.style.SUCCESS(
                f"Repair OK {app_label}.{migration_name}: {', '.join(check_tables)}"
            )
        )

    def _reapply_migration_specs(
        self,
        db_alias: str,
        specs: list[str],
        *,
        verbosity: int,
        no_input: bool,
    ) -> None:
        """Desmarca migraciones AddField/AlterField (y posteriores de la app) y re-
        migra.

        A diferencia de --repair/--repair-migration (CreateModel/tablas), esto sirve
        cuando la fila en django_migrations existe pero el DDL no quedó en Postgres.
        """
        from django.db.migrations.loader import MigrationLoader
        from django.db.migrations.recorder import MigrationRecorder

        if not specs:
            return

        conn = connections[db_alias]
        loader = MigrationLoader(conn, replace_migrations=False)
        recorder = MigrationRecorder(conn)
        apps_to_migrate: set[str] = set()

        for spec in specs:
            app_label, migration_name = self._parse_migration_spec(spec)
            try:
                loader.get_migration(app_label, migration_name)
            except KeyError as exc:
                raise CommandError(
                    f"No existe la migración en el código: {app_label}.{migration_name}"
                ) from exc

            applied = set(recorder.applied_migrations())
            if (app_label, migration_name) not in applied:
                self.stdout.write(
                    self.style.WARNING(
                        f"Reapply omitido: {app_label}.{migration_name} no figura "
                        f"aplicada en {db_alias} (migrate normal la aplicará)."
                    )
                )
                apps_to_migrate.add(app_label)
                continue

            self.stdout.write(
                self.style.WARNING(
                    f"Reapply {db_alias}: desmarcando {app_label}.{migration_name} "
                    "y posteriores de la misma app..."
                )
            )
            self._unapply_migration_cascade_for_repair(
                loader, recorder, app_label, migration_name
            )
            apps_to_migrate.add(app_label)

        for app_label in sorted(apps_to_migrate):
            self.stdout.write(
                f"Re-ejecutando migraciones de {app_label} en {db_alias}..."
            )
            while True:
                try:
                    call_command(
                        "migrate",
                        app_label,
                        database=db_alias,
                        verbosity=verbosity,
                        no_input=no_input,
                    )
                    break
                except ProgrammingError as exc:
                    err_msg = str(exc).lower()
                    if "already exists" in err_msg:
                        self._handle_migration_duplicate_object(
                            db_alias,
                            app_label_filter=app_label,
                            verbosity=verbosity,
                            no_input=no_input,
                            from_repair_loop=True,
                        )
                        continue
                    if self._try_repair_removefield_only_migration_column_gone(
                        db_alias,
                        exc,
                        app_label_filter=app_label,
                        verbosity=verbosity,
                    ):
                        continue
                    raise
                except IntegrityError as exc:
                    if self._try_repair_inventory_0017_request_uuid_duplicates(
                        db_alias,
                        exc,
                        verbosity=verbosity,
                    ):
                        continue
                    raise
                except ValueError as exc:
                    if self._try_repair_wrong_number_constraints(
                        db_alias, exc, verbosity=verbosity
                    ):
                        continue
                    raise

            self.stdout.write(
                self.style.SUCCESS(
                    f"Reapply OK: migraciones de {app_label} aplicadas en {db_alias}."
                )
            )

    def _repair_migration_specs(
        self,
        db_alias: str,
        table_specs: list,
        migration_specs: list,
        *,
        verbosity: int,
        no_input: bool,
    ) -> None:
        """
        Re-ejecuta migraciones cuyas tablas no existen aunque figuren aplicadas.
        """
        from django.db.migrations.loader import MigrationLoader
        from django.db.migrations.recorder import MigrationRecorder

        conn = connections[db_alias]
        loader = MigrationLoader(conn, replace_migrations=False)
        recorder = MigrationRecorder(conn)

        for spec in migration_specs:
            app_label, migration_name = self._parse_migration_spec(spec)
            try:
                migration = loader.get_migration(app_label, migration_name)
            except KeyError as exc:
                raise CommandError(
                    f"No existe la migración en el código: {app_label}.{migration_name}"
                ) from exc
            check_tables = self._tables_created_by_migration(app_label, migration)
            if not check_tables:
                self.stdout.write(
                    self.style.WARNING(
                        f"{app_label}.{migration_name} no tiene CreateModel; repair omitido"
                    )
                )
                continue
            self._execute_repair_migration(
                db_alias,
                app_label,
                migration_name,
                check_tables,
                loader=loader,
                recorder=recorder,
                verbosity=verbosity,
                no_input=no_input,
            )

        for spec in table_specs:
            table_name, app_label, migration_name = self._parse_repair_spec(spec)
            try:
                loader.get_migration(app_label, migration_name)
            except KeyError as exc:
                raise CommandError(
                    f"No existe la migración en el código: {app_label}.{migration_name}"
                ) from exc
            self._execute_repair_migration(
                db_alias,
                app_label,
                migration_name,
                [table_name],
                loader=loader,
                recorder=recorder,
                verbosity=verbosity,
                no_input=no_input,
            )

    def _migrate_single_empresa(self, empresa_id: int, options: dict) -> bool:
        """Ejecuta migraciones para una sola empresa.

        Retorna True si OK, False si la BD no existe o no se pudo resolver.
        """
        db_alias = f"empresa_{empresa_id}"

        from django.conf import settings

        if db_alias not in settings.DATABASES:
            from ewoa.core.services.company_db_resolver import get_company_db_name

            if not get_company_db_name(empresa_id):
                self.stderr.write(
                    self.style.ERROR(
                        f"No existe SuscriptorEmpresa con id={empresa_id} o no se pudo resolver la BD"
                    )
                )
                return False
            self.stdout.write(f"BD {db_alias} registrada.")

        verbosity = options["verbosity"]
        self._log_resolved_db_config(empresa_id, db_alias, verbosity)
        no_input = options.get("no_input", False)
        fake_initial = options.get("fake_initial", False)
        fake_migrations = options.get("fake_migrations") or []
        only_migrations = options.get("only_migrations") or []
        record_specs = options.get("record_applied_migrations") or []
        record_applied_all = options.get("record_applied_all", False)
        record_applied_exclude_migrations = (
            options.get("record_applied_exclude_migrations") or []
        )
        record_applied_exclude_git_diff = options.get("record_applied_exclude_git_diff")
        record_applied_exclude_from_file = options.get(
            "record_applied_exclude_from_file"
        )
        repair_specs = options.get("repair_specs") or []
        repair_migration_specs = options.get("repair_migration_specs") or []
        repair_scan = options.get("repair_scan", False)
        repair_scan_dry_run = options.get("repair_scan_dry_run", False)
        reapply_migrations = options.get("reapply_migrations") or []

        try:
            self._ejecutar_migraciones_empresa(
                db_alias=db_alias,
                verbosity=verbosity,
                no_input=no_input,
                fake_initial=fake_initial,
                fake_migrations=fake_migrations,
                only_migrations=only_migrations,
                record_specs=record_specs,
                record_applied_all=record_applied_all,
                record_applied_exclude_migrations=record_applied_exclude_migrations,
                record_applied_exclude_git_diff=record_applied_exclude_git_diff,
                record_applied_exclude_from_file=record_applied_exclude_from_file,
                repair_specs=repair_specs,
                repair_migration_specs=repair_migration_specs,
                repair_scan=repair_scan,
                repair_scan_dry_run=repair_scan_dry_run,
                reapply_migrations=reapply_migrations,
                skip_migrate_after_scan=self._should_skip_migrate_after_dry_run(
                    options
                ),
                app_label=options.get("app_label"),
                verify_contabilidad_ia_block=options.get(
                    "verify_contabilidad_ia_block", False
                ),
                fix_contabilidad_ia_block=options.get(
                    "fix_contabilidad_ia_block", False
                ),
            )
            return True
        except OperationalError as exc:
            if self._is_missing_database_error(exc):
                self._warn_empresa_bd_inexistente(empresa_id, db_alias, exc)
                return False
            if self._is_connection_access_error(exc):
                self._warn_empresa_connection_error(empresa_id, db_alias, exc)
                return False
            raise
        except (CommandError, ProgrammingError, InterfaceError, InternalError) as exc:
            self.stderr.write(
                self.style.ERROR(
                    f"Empresa {empresa_id} ({db_alias}): migrate falló; se omite. {exc}"
                )
            )
            return False
        except TransactionManagementError as exc:
            if "atomic" in str(exc).lower():
                self.stderr.write(
                    self.style.ERROR(
                        f"Empresa {empresa_id} ({db_alias}): migrate falló; se omite. "
                        f"{exc}"
                    )
                )
                return False
            raise
        finally:
            if db_alias in connections:
                connections[db_alias].close()

    def _sync_company_role_groups(self, db_alias: str, verbosity: int) -> None:
        try:
            from ewoa.users.services.user_role_service import ensure_company_role_groups

            ensure_company_role_groups(db_alias)
            if verbosity >= 1:
                self.stdout.write(
                    f"Grupos Administrador/Estandar sincronizados en {db_alias}."
                )
        except Exception as exc:
            self.stdout.write(
                self.style.WARNING(
                    f"No se pudieron sincronizar grupos de rol en {db_alias}: {exc}"
                )
            )

    def _ejecutar_migraciones_empresa(
        self,
        *,
        db_alias: str,
        verbosity: int,
        no_input: bool,
        fake_initial: bool,
        fake_migrations: list,
        only_migrations: list,
        record_specs: list,
        record_applied_all: bool = False,
        record_applied_exclude_migrations: list | None = None,
        record_applied_exclude_git_diff: str | None = None,
        record_applied_exclude_from_file: str | None = None,
        repair_specs: list | None = None,
        repair_migration_specs: list | None = None,
        repair_scan: bool = False,
        repair_scan_dry_run: bool = False,
        reapply_migrations: list | None = None,
        skip_migrate_after_scan: bool = False,
        app_label: str | None = None,
        verify_contabilidad_ia_block: bool = False,
        fix_contabilidad_ia_block: bool = False,
    ) -> None:
        if verify_contabilidad_ia_block:
            ok = self._verify_contabilidad_ia_block(
                db_alias,
                verbosity=verbosity,
                fix=fix_contabilidad_ia_block,
            )
            if not ok:
                raise CommandError(
                    f"Verificación bloque IA incompleta en {db_alias}. "
                    "Use --fix-contabilidad-ia-block o --reapply-migration."
                )
            if not self._migrate_after_verify(
                {
                    "verify_contabilidad_ia_block": verify_contabilidad_ia_block,
                    "fix_contabilidad_ia_block": fix_contabilidad_ia_block,
                    "repair_scan": repair_scan,
                    "repair_scan_dry_run": repair_scan_dry_run,
                    "repair_specs": repair_specs,
                    "repair_migration_specs": repair_migration_specs,
                    "reapply_migrations": reapply_migrations,
                    "only_migrations": only_migrations,
                    "fake_migrations": fake_migrations,
                    "fake_initial": fake_initial,
                    "record_applied_migrations": record_specs,
                    "record_applied_all": record_applied_all,
                }
            ):
                return

        if repair_scan or repair_scan_dry_run:
            self._repair_scan(
                db_alias,
                app_label_filter=app_label,
                dry_run=repair_scan_dry_run and not repair_scan,
                verbosity=verbosity,
                no_input=no_input,
            )

        if repair_specs or repair_migration_specs:
            self._repair_migration_specs(
                db_alias,
                repair_specs or [],
                repair_migration_specs or [],
                verbosity=verbosity,
                no_input=no_input,
            )

        if reapply_migrations:
            self._reapply_migration_specs(
                db_alias,
                reapply_migrations,
                verbosity=verbosity,
                no_input=no_input,
            )

        if skip_migrate_after_scan:
            return

        # Si solo se pidió reapply (ya migró esa app), no hace falta migrate global.
        if reapply_migrations and not (
            record_specs
            or record_applied_all
            or fake_migrations
            or only_migrations
            or repair_specs
            or repair_migration_specs
            or repair_scan
            or fake_initial
        ):
            self._sync_company_role_groups(db_alias, verbosity)
            return

        if record_specs:
            self._record_applied_specs(db_alias, record_specs, verbosity)

        if record_applied_all:
            exclude_keys: set[tuple[str, str]] = set()
            for spec in record_applied_exclude_migrations or []:
                exclude_keys.add(self._parse_migration_spec(spec))
            if record_applied_exclude_from_file:
                exclude_keys |= self._migration_specs_from_file(
                    record_applied_exclude_from_file
                )
            if record_applied_exclude_git_diff:
                rng = record_applied_exclude_git_diff.strip()
                exclude_keys |= self._resolve_record_applied_exclude_git_diff(
                    rng, verbosity=verbosity
                )
            if verbosity >= 1 and exclude_keys:
                muestra = sorted(f"{a}.{n}" for a, n in exclude_keys)[:20]
                suf = "" if len(exclude_keys) <= 20 else "..."
                self.stdout.write(
                    self.style.WARNING(
                        f"{db_alias}: --record-applied-all excluye "
                        f"{len(exclude_keys)} migración(es): {muestra}{suf}"
                    )
                )
            n_rec = self._record_applied_all_pending(
                db_alias, exclude_keys=exclude_keys, verbosity=verbosity
            )
            self.stdout.write(
                self.style.SUCCESS(
                    f"{db_alias}: --record-applied-all registró {n_rec} migración(es)."
                )
            )
            if record_applied_all and not (
                record_specs
                or fake_migrations
                or only_migrations
                or repair_specs
                or repair_migration_specs
                or repair_scan
                or repair_scan_dry_run
                or fake_initial
                or reapply_migrations
            ):
                self._sync_company_role_groups(db_alias, verbosity)
                return

        for spec in fake_migrations:
            part = spec.strip().split(".")
            if len(part) == 2:
                app_label, migration_name = part[0], part[1]
                call_command(
                    "migrate",
                    app_label,
                    migration_name,
                    database=db_alias,
                    fake=True,
                    verbosity=verbosity,
                )
                self.stdout.write(f"Fake: {app_label}.{migration_name}")

        if only_migrations:
            for spec in only_migrations:
                part = spec.strip().split(".")
                if len(part) == 2:
                    app_label, migration_name = part[0], part[1]
                    self.stdout.write(
                        f"Ejecutando {app_label}.{migration_name} en {db_alias}..."
                    )
                    call_command(
                        "migrate",
                        app_label,
                        migration_name,
                        database=db_alias,
                        verbosity=verbosity,
                        no_input=no_input,
                    )
            self.stdout.write(
                self.style.SUCCESS(f"Migraciones indicadas aplicadas en {db_alias}.")
            )
            return

        atomic_reset_retries = 0
        while True:
            try:
                migrate_kwargs = {
                    "database": db_alias,
                    "verbosity": verbosity,
                    "no_input": no_input,
                    "fake_initial": fake_initial,
                }
                if app_label:
                    call_command("migrate", app_label, **migrate_kwargs)
                else:
                    call_command("migrate", **migrate_kwargs)
                break
            except InconsistentMigrationHistory as e:
                match = re.search(
                    r"Migration (\S+) is applied before its dependency (\S+) on database",
                    str(e),
                )
                if not match:
                    raise
                child_migration, dep_migration = match.group(1), match.group(2)
                dep_app, dep_name = dep_migration.split(".", 1)
                from django.db.migrations.loader import MigrationLoader
                from django.db.migrations.recorder import MigrationRecorder

                conn = connections[db_alias]
                loader = MigrationLoader(conn, replace_migrations=False)
                recorder = MigrationRecorder(conn)
                dep_mig = loader.get_migration(dep_app, dep_name)
                dep_tables = self._tables_created_by_migration(dep_app, dep_mig)
                missing_tables = [
                    t for t in dep_tables if not self._table_exists(db_alias, t)
                ]
                if missing_tables:
                    self.stdout.write(
                        self.style.WARNING(
                            f"Historial inconsistente en {db_alias}: {child_migration} sin "
                            f"{dep_migration}; reparando dependencia (faltan "
                            f"{', '.join(missing_tables)})."
                        )
                    )
                    self._execute_repair_migration(
                        db_alias,
                        dep_app,
                        dep_name,
                        dep_tables,
                        loader=loader,
                        recorder=recorder,
                        verbosity=verbosity,
                        no_input=no_input,
                        skip_prerequisites=True,
                    )
                    continue
                self.stdout.write(
                    self.style.WARNING(
                        f"Historial inconsistente en {db_alias}: {child_migration} figura "
                        f"aplicada sin su dependencia {dep_migration}; se registra la dependencia."
                    )
                )
                self._record_applied_specs(db_alias, [dep_migration], verbosity)
            except (ProgrammingError, InternalError) as e:
                err_msg = str(e).lower()
                if "current transaction is aborted" in err_msg:
                    self._reset_connection_after_migrate_failure(db_alias)
                    continue
                if "already exists" in err_msg:
                    self._reset_connection_after_migrate_failure(db_alias)
                    self._handle_migration_duplicate_object(
                        db_alias,
                        app_label_filter=app_label,
                        verbosity=verbosity,
                        no_input=no_input,
                    )
                    continue
                if self._try_repair_removefield_only_migration_column_gone(
                    db_alias,
                    e,
                    app_label_filter=app_label,
                    verbosity=verbosity,
                ):
                    continue
                if self._try_repair_missing_relation_from_migrate_error(
                    db_alias,
                    e,
                    verbosity=verbosity,
                    no_input=no_input,
                ):
                    continue
                raise
            except IntegrityError as e:
                if self._try_repair_inventory_0017_request_uuid_duplicates(
                    db_alias,
                    e,
                    verbosity=verbosity,
                ):
                    continue
                raise
            except ValueError as exc:
                if self._try_repair_wrong_number_constraints(
                    db_alias, exc, verbosity=verbosity
                ):
                    continue
                raise
            except TransactionManagementError as exc:
                if "atomic" not in str(exc).lower():
                    raise
                atomic_reset_retries += 1
                if atomic_reset_retries > 3:
                    raise
                self.stdout.write(
                    self.style.WARNING(
                        f"Conexión en estado atómico inválido en {db_alias}; "
                        f"reiniciando y reintentando migrate..."
                    )
                )
                self._reset_connection_after_migrate_failure(db_alias)
                continue

        self.stdout.write(self.style.SUCCESS(f"Migraciones aplicadas en {db_alias}."))
        self._sync_company_role_groups(db_alias, verbosity)

    def _ensure_agenda_public_token_index_catalog(self, verbosity: int = 1) -> None:
        """
        Índice token agenda en catálogo (default); idempotente.
        """
        from ewoa.agenda.services.agenda_admin_index_db import (
            ensure_agenda_public_token_index_table,
        )

        try:
            ensure_agenda_public_token_index_table("default")
            if verbosity >= 1:
                self.stdout.write("Catálogo: agenda_public_token_index verificado.")
        except Exception as exc:
            self.stderr.write(
                self.style.WARNING(
                    "No se pudo asegurar agenda_public_token_index en catálogo: "
                    f"{exc}"
                )
            )

    def handle(self, *args, **options):
        empresa_id = options["empresa_id"]
        record_specs = options.get("record_applied_migrations") or []
        if (
            options.get("repair_scan") or options.get("repair_scan_dry_run")
        ) and empresa_id is None:
            modo = "dry-run" if options.get("repair_scan_dry_run") else "repair"
            self.stdout.write(
                self.style.WARNING(f"--repair-scan ({modo}) en todas las empresas")
            )
        if record_specs and empresa_id is None:
            self.stdout.write(
                self.style.WARNING(
                    f"--record-applied en todas las empresas: {record_specs}"
                )
            )

        try:
            self._handle_migrate_empresa(empresa_id, options)
        finally:
            self._ensure_agenda_public_token_index_catalog(options.get("verbosity", 1))

    def _handle_migrate_empresa(self, empresa_id, options):
        if empresa_id is None:
            # Sin ID: migrar todas las empresas desde SuscriptorEmpresa (BD default)
            ids = self._obtener_ids_empresas()
            exclude_ids = set(options.get("exclude_empresa_ids") or [])
            if exclude_ids:
                self.stdout.write(
                    self.style.WARNING(
                        f"Omitiendo empresas (--exclude): {sorted(exclude_ids)}"
                    )
                )
            ids_a_migrar = [eid for eid in ids if eid not in exclude_ids]
            if not ids:
                self.stdout.write(
                    self.style.WARNING(
                        "No hay empresas en SuscriptorEmpresa (BD default)."
                    )
                )
                return
            if not ids_a_migrar:
                self.stdout.write(
                    self.style.WARNING(
                        "Todas las empresas quedaron excluidas; no hay nada que migrar."
                    )
                )
                return
            self.stdout.write(
                f"Migrando {len(ids_a_migrar)} empresa(s) de {len(ids)} totales: {ids_a_migrar}"
            )
            ok_count = 0
            for eid in ids_a_migrar:
                self.stdout.write(f"--- Empresa {eid} ---")
                if self._migrate_single_empresa(eid, options):
                    ok_count += 1
            omitidas = len(ids_a_migrar) - ok_count
            self.stdout.write(
                self.style.SUCCESS(
                    f"Migraciones aplicadas en {ok_count}/{len(ids_a_migrar)} empresa(s)."
                )
            )
            if omitidas:
                self.stdout.write(
                    self.style.WARNING(
                        f"{omitidas} empresa(s) omitida(s) o con error de migrate "
                        f"(BD inexistente, no resuelta o CommandError)."
                    )
                )
        else:
            # Con ID: migrar solo esa empresa
            if not self._migrate_single_empresa(empresa_id, options):
                self.stdout.write(
                    self.style.WARNING(
                        f"No se migró la empresa {empresa_id} (BD inexistente, no resuelta "
                        f"o error de migrate)."
                    )
                )
