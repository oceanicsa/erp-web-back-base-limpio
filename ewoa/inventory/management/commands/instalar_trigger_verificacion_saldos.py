"""
Comando para instalar el trigger de verificación de saldos.

Este comando instala las funciones y triggers que verifican
que los saldos calculados sean correctos comparándolos con
los movimientos reales en inm_documento_item.
"""

import logging
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction

LOGGER = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Instala el trigger de verificación de saldos de inventario"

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
            / "procedimiento_verificacion_saldos.sql"
        )

        if not sql_path.exists():
            raise CommandError(f"No se encontró el archivo SQL requerido: {sql_path}")

        sql_script = sql_path.read_text(encoding="utf-8")

        try:
            with transaction.atomic(using=database):
                with connections[database].cursor() as cursor:
                    cursor.execute(sql_script)
        except Exception as exc:
            LOGGER.exception("Error instalando trigger de verificación de saldos.")
            self.stderr.write(
                self.style.ERROR(f"Error al instalar el trigger de verificación: {exc}")
            )
            raise

        self.stdout.write(
            self.style.SUCCESS(
                "✅ Trigger de verificación de saldos instalado correctamente"
            )
        )
        self.stdout.write("   - Función fn_calcular_saldo_esperado creada")
        self.stdout.write("   - Función fn_verificar_saldo creada")
        self.stdout.write("   - Función fn_verificar_saldos_periodo creada")
        self.stdout.write("   - Función fn_verificar_saldos_producto creada")
        self.stdout.write("   - Trigger trg_verificar_saldo_producto instalado")
        self.stdout.write("")
        self.stdout.write("💡 Para habilitar la verificación automática, configura:")
        self.stdout.write("   empresa_saldos_inv_verificar_automaticamente = 'true'")
        self.stdout.write("   en la tabla configuracion")
