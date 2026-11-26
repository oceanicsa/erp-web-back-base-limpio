"""Django management command para poblar la tabla TipoDocumento con datos maestros.

Uso:
    python manage.py poblar_tipos_documento
        → Todas las empresas (SuscriptorEmpresa en BD default / admin).

    python manage.py poblar_tipos_documento 175
        → Solo la empresa con id 175.

    python manage.py poblar_tipos_documento --solo-default
        → Solo la BD default (útil en entornos locales sin tenants).
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from django.db.utils import OperationalError
from django.utils.translation import gettext as _

from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.constants.tipo_documento_maestros_seed import (
    EXTRA_COLUMN_DEFAULTS,
    SYNC_ON_CONFLICT_FIELDS,
    TIPO_DOCUMENTO_MAESTROS_SEED,
)
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.services.tipo_documento_menu_flags_default_service import (
    aplicar_menu_facturacion_flags_defecto,
)
from ewoa.inventory.services.tipo_documento_seed_service import (
    ensure_consumo_kits_tipos_documento,
)

CODIGOS_MAESTROS = tuple(row["codigo"] for row in TIPO_DOCUMENTO_MAESTROS_SEED) + (
    TipoDocumentoConstants.CODIGO_CONSUMO_KITS,
    "REM",
)


class Command(BaseCommand):
    """
    Management command para poblar TipoDocumento con datos maestros.
    """

    help = (
        "Pobla/actualiza tipos de documento maestros. "
        "Sin argumentos: todas las empresas. Con ID: solo esa empresa. "
        "Requiere BD default apuntando al admin (SuscriptorEmpresa)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "empresa_id",
            nargs="?",
            type=int,
            default=None,
            help="ID de SuscriptorEmpresa (ej.: 175). Si no se pasa, procesa todas.",
        )
        parser.add_argument(
            "--solo-default",
            action="store_true",
            help="Sembrar solo la BD default (no recorre empresas tenant).",
        )

    def _obtener_ids_empresas(self):
        return list(
            SuscriptorEmpresa.objects.using("default").values_list("id", flat=True)
        )

    @staticmethod
    def _is_missing_database_error(exc: BaseException) -> bool:
        if not isinstance(exc, OperationalError):
            return False
        msg = str(exc).lower()
        return "does not exist" in msg and "database" in msg

    @staticmethod
    def _table_columns(cursor) -> dict:
        cursor.execute(
            """
            SELECT column_name, is_nullable, column_default
            FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = 'inp_tipo_documento'
            """
        )
        return {
            row[0]: {"nullable": row[1] == "YES", "default": row[2]}
            for row in cursor.fetchall()
        }

    @staticmethod
    def _table_exists(cursor) -> bool:
        cursor.execute("SELECT to_regclass('public.inp_tipo_documento') IS NOT NULL")
        return bool(cursor.fetchone()[0])

    @classmethod
    def _upsert_row(cls, cursor, row: dict, table_columns: dict) -> None:
        payload = dict(row)
        for column, default_value in EXTRA_COLUMN_DEFAULTS.items():
            if column in table_columns and column not in payload:
                payload[column] = default_value

        if "uuid" in payload and "uuid" in table_columns:
            cursor.execute(
                """
                SELECT 1 FROM inp_tipo_documento
                WHERE uuid = %s AND codigo <> %s
                LIMIT 1
                """,
                [payload["uuid"], payload["codigo"]],
            )
            if cursor.fetchone():
                payload.pop("uuid")

        insert_columns = []
        placeholders = []
        values = []
        for column, value in payload.items():
            if column not in table_columns:
                continue
            insert_columns.append(column)
            placeholders.append("%s")
            values.append(value)

        for timestamp_column in ("created_at", "updated_at"):
            if (
                timestamp_column in table_columns
                and timestamp_column not in insert_columns
            ):
                insert_columns.append(timestamp_column)
                placeholders.append("NOW()")

        update_fields = [
            field for field in SYNC_ON_CONFLICT_FIELDS if field in insert_columns
        ]
        update_clause = ", ".join(
            f"{field} = EXCLUDED.{field}" for field in update_fields
        )
        if update_clause:
            update_clause = f"{update_clause}, updated_at = NOW()"
        else:
            update_clause = "updated_at = NOW()"

        sql = (
            f"INSERT INTO inp_tipo_documento ({', '.join(insert_columns)}) "
            f"VALUES ({', '.join(placeholders)}) "
            f"ON CONFLICT (codigo) DO UPDATE SET {update_clause}"
        )
        cursor.execute(sql, values)

    @classmethod
    def _apply_seed(cls, cursor) -> None:
        table_columns = cls._table_columns(cursor)
        if "codigo" not in table_columns:
            raise RuntimeError(
                "La tabla inp_tipo_documento no existe o está incompleta."
            )

        for row in TIPO_DOCUMENTO_MAESTROS_SEED:
            cls._upsert_row(cursor, row, table_columns)

    def _poblar_en_db(self, db_alias: str, etiqueta: str) -> bool:
        """Sembra tipos maestros en db_alias.

        Retorna True si OK.
        """
        if db_alias != "default":
            set_current_db_name(db_alias)

        try:
            conn = connections[db_alias]
            with conn.cursor() as cursor:
                if not self._table_exists(cursor):
                    self.stdout.write(
                        self.style.WARNING(
                            f"{etiqueta}: sin tabla inp_tipo_documento; se omite."
                        )
                    )
                    return False

                existentes = set(
                    TipoDocumento.objects.filter(
                        codigo__in=CODIGOS_MAESTROS
                    ).values_list("codigo", flat=True)
                )
                faltantes = [c for c in CODIGOS_MAESTROS if c not in existentes]

                if faltantes:
                    self.stdout.write(
                        f"{etiqueta}: cargando faltantes ({len(faltantes)}): "
                        f"{', '.join(faltantes)}"
                    )
                else:
                    self.stdout.write(
                        f"{etiqueta}: sincronizando campos maestros "
                        f"({', '.join(SYNC_ON_CONFLICT_FIELDS)})..."
                    )

                self._apply_seed(cursor)

            # CONK/REM y preset kit_generar_consumo (fuera del seed SQL).
            ensure_consumo_kits_tipos_documento()
            aplicar_menu_facturacion_flags_defecto(using=db_alias)

            existentes_despues = set(
                TipoDocumento.objects.filter(codigo__in=CODIGOS_MAESTROS).values_list(
                    "codigo", flat=True
                )
            )
            aun_faltantes = [c for c in CODIGOS_MAESTROS if c not in existentes_despues]
            if aun_faltantes:
                raise RuntimeError(
                    "Siguen faltando tipos maestros: " f"{', '.join(aun_faltantes)}"
                )

            self.stdout.write(
                self.style.SUCCESS(
                    f"{etiqueta}: ✅ {len(existentes_despues)}/{len(CODIGOS_MAESTROS)} tipos listos"
                )
            )
            return True
        except Exception as exc:
            self.stderr.write(self.style.ERROR(f"{etiqueta}: ❌ {exc}"))
            return False
        finally:
            if db_alias != "default":
                clear_current_db_name()
            if db_alias in connections:
                connections[db_alias].close()

    def _poblar_en_empresa(self, empresa_id: int) -> bool:
        db_alias = get_company_db_name(empresa_id)
        if not db_alias:
            self.stderr.write(
                self.style.ERROR(
                    f"Empresa {empresa_id}: no se pudo resolver la BD tenant."
                )
            )
            return False

        try:
            return self._poblar_en_db(db_alias, f"Empresa {empresa_id} ({db_alias})")
        except OperationalError as exc:
            if self._is_missing_database_error(exc):
                self.stderr.write(
                    self.style.WARNING(
                        f"Empresa {empresa_id} ({db_alias}): BD no existe; se omite."
                    )
                )
                return False
            raise

    def handle(self, *args, **options):
        if options["solo_default"]:
            if not self._poblar_en_db("default", "BD default"):
                raise CommandError(_("No se pudieron sembrar tipos en la BD default."))
            return

        empresa_id = options["empresa_id"]
        if empresa_id is not None:
            if not self._poblar_en_empresa(empresa_id):
                raise CommandError(
                    f"No se pudieron sembrar tipos de documento en empresa {empresa_id}."
                )
            return

        ids = self._obtener_ids_empresas()
        if not ids:
            self.stdout.write(
                self.style.WARNING(
                    "No hay empresas en SuscriptorEmpresa (BD default). "
                    "Use --solo-default para la BD local."
                )
            )
            return

        self.stdout.write(f"Sembrando tipos de documento en {len(ids)} empresa(s)...")
        ok_count = 0
        fail_count = 0
        skip_count = 0

        for eid in ids:
            self.stdout.write(f"--- Empresa {eid} ---")
            try:
                result = self._poblar_en_empresa(eid)
                if result:
                    ok_count += 1
                else:
                    skip_count += 1
            except Exception as exc:
                fail_count += 1
                self.stderr.write(
                    self.style.ERROR(f"Error inesperado en empresa {eid}: {exc}")
                )

        self.stdout.write(
            self.style.SUCCESS(
                f"Resumen: {ok_count} OK, {skip_count} omitidas, {fail_count} con error "
                f"(de {len(ids)} empresa(s))."
            )
        )
        if fail_count:
            raise CommandError(
                f"Siembra incompleta: {fail_count} empresa(s) con error."
            )
