import logging
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction

LOGGER = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Instala o actualiza el procedimiento y trigger de saldos de inventario."

    def add_arguments(self, parser):
        parser.add_argument(
            "--database",
            default="default",
            help="Alias de la base de datos donde instalar (default: default).",
        )

    def handle(self, *args, **options):
        database = options["database"]
        if database not in connections:
            raise CommandError(
                f"Base de datos '{database}' no existe en la configuración."
            )

        sql_path = (
            Path(__file__).resolve().parents[2]
            / "utils_scripts_db"
            / "procedures"
            / "procedimiento_saldo_producto.sql"
        )

        if not sql_path.exists():
            raise CommandError(f"No se encontró el archivo SQL requerido: {sql_path}")

        sql_script = sql_path.read_text(encoding="utf-8")

        try:
            with transaction.atomic(using=database):
                with connections[database].cursor() as cursor:
                    cursor.execute(sql_script)
        except Exception as exc:
            LOGGER.exception("Error instalando trigger de saldos.")
            detail = str(exc)
            self.stderr.write(
                self.style.ERROR(f"Error al instalar el trigger de saldos: {detail}")
            )
            if "must be owner of function" in detail.lower():
                self.stderr.write(
                    self.style.WARNING(
                        "Las funciones SQL (p. ej. fn_parse_boolean_config) tienen otro "
                        "dueño (suele ser postgres). Como superuser en la BD del tenant:\n"
                        "  psql -U postgres -d <empresa_N> -v ON_ERROR_STOP=1 "
                        "-f scripts/fix_trigger_saldos_functions_owner.sql\n"
                        "Luego vuelva a ejecutar instalar_triggers_empresa."
                    )
                )
            raise

        self.stdout.write(
            self.style.SUCCESS("Trigger de saldos instalado/actualizado correctamente.")
        )
        if database == "default":
            self.stdout.write(
                self.style.WARNING(
                    "Nota: en entorno multi-empresa los documentos de inventario usan la BD "
                    "de cada tenant. Para aplicar el trigger donde operan los usuarios, ejecute: "
                    "python manage.py instalar_triggers_empresa <empresa_id>"
                )
            )
