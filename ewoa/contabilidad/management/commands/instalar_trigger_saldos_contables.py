import logging
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction

LOGGER = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Instala o actualiza funciones y triggers de saldos contables "
        "(cte_saldo_contable / ctm_documento_item / ctm_documento)."
    )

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
            / "procedimiento_saldo_contable.sql"
        )

        if not sql_path.exists():
            raise CommandError(f"No se encontró el archivo SQL requerido: {sql_path}")

        sql_script = sql_path.read_text(encoding="utf-8")

        try:
            with transaction.atomic(using=database):
                with connections[database].cursor() as cursor:
                    cursor.execute(sql_script)
        except Exception as exc:
            LOGGER.exception("Error instalando triggers de saldos contables.")
            self.stderr.write(
                self.style.ERROR(
                    f"Error al instalar triggers de saldos contables: {exc}"
                )
            )
            raise

        self.stdout.write(
            self.style.SUCCESS(
                "Triggers y procedimientos de saldos contables "
                "instalados/actualizados correctamente."
            )
        )
