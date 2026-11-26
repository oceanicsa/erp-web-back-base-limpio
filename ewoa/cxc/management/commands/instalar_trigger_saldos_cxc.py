import logging
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction

# pylint: disable=no-member
LOGGER = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Instala o actualiza funciones y triggers de saldos CxC."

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
            / "procedimiento_saldo_cxc.sql"
        )
        if not sql_path.exists():
            raise CommandError(f"No se encontró el archivo SQL requerido: {sql_path}")

        sql_script = sql_path.read_text(encoding="utf-8")

        try:
            with transaction.atomic(using=database):
                with connections[database].cursor() as cursor:
                    cursor.execute(sql_script)
        except Exception as exc:  # noqa: BLE001
            LOGGER.exception("Error instalando trigger de saldos CxC.")
            self.stderr.write(
                self.style.ERROR(
                    f"Error al instalar funciones/triggers de saldos CxC: {exc}"
                )
            )
            raise

        self.stdout.write(
            self.style.SUCCESS(
                "Funciones y triggers de saldos CxC instalados/actualizados correctamente."
            )
        )
