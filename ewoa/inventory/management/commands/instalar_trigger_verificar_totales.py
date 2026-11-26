"""
Comando para instalar el procedimiento de verificación y recálculo de totales de documentos.

Este comando instala las funciones que verifican y recalculan los totales
de los documentos de inventario basándose en los items.
"""

import logging
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction

LOGGER = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Instala el procedimiento de verificación y recálculo de totales de documentos de inventario"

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
            / "procedimiento_verificar_totales_documentos.sql"
        )

        if not sql_path.exists():
            raise CommandError(f"No se encontró el archivo SQL requerido: {sql_path}")

        sql_script = sql_path.read_text(encoding="utf-8")

        try:
            with transaction.atomic(using=database):
                with connections[database].cursor() as cursor:
                    cursor.execute(sql_script)
        except Exception as exc:
            LOGGER.exception(
                "Error instalando procedimiento de verificación de totales."
            )
            self.stderr.write(
                self.style.ERROR(
                    f"Error al instalar el procedimiento de verificación de totales: {exc}"
                )
            )
            raise

        self.stdout.write(
            self.style.SUCCESS(
                "✅ Procedimiento de verificación de totales instalado correctamente"
            )
        )
        self.stdout.write("   - Función fn_validar_periodo_abierto creada")
        self.stdout.write(
            "   - Función fn_verificar_recalcular_totales_documentos creada"
        )
        self.stdout.write("   - Función fn_verificar_totales_documentos_detalle creada")
        self.stdout.write("")
