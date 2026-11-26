"""Instala funciones de verificación / corrección de saldos CxC (PostgreSQL)."""

import logging
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction

LOGGER = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Instala fn_verificar_saldos_cxc_detalle y fn_verificar_recalcular_saldos_cxc. "
        "Requiere fn_validar_periodo_abierto (instalar_trigger_verificar_totales) y "
        "procedimiento_saldo_cxc (instalar_trigger_saldos_cxc)."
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
            / "procedimiento_verificar_saldos_cxc.sql"
        )
        if not sql_path.exists():
            raise CommandError(f"No se encontró el archivo SQL requerido: {sql_path}")

        sql_script = sql_path.read_text(encoding="utf-8")

        try:
            with transaction.atomic(using=database):
                with connections[database].cursor() as cursor:
                    cursor.execute(sql_script)
        except Exception as exc:  # noqa: BLE001
            LOGGER.exception("Error instalando verificación de saldos CxC.")
            self.stderr.write(
                self.style.ERROR(f"Error al instalar verificación de saldos CxC: {exc}")
            )
            raise

        self.stdout.write(
            self.style.SUCCESS("Procedimiento de verificación de saldos CxC instalado.")
        )
        self.stdout.write("   - fn_verificar_saldos_cxc_detalle")
        self.stdout.write("   - fn_verificar_recalcular_saldos_cxc")
